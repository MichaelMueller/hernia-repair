/*
 * Minimal, dependency-free DICOM Part10 parser + anonymizer.
 *
 * Scope (deliberately conservative — fails loudly rather than risking a
 * silent under-scrub on input it doesn't fully understand):
 *   - Only uncompressed Explicit-VR-LE and Implicit-VR-LE transfer syntaxes
 *     are supported. Anything else (JPEG/RLE-encapsulated pixel data, big
 *     endian, deflated) is rejected with a clear error.
 *   - Any element with an undefined length (0xFFFFFFFF) is rejected, EXCEPT
 *     that this is how most compressed pixel data and many implicit-VR
 *     sequences are encoded, so those files are rejected rather than
 *     mis-parsed.
 *   - Sequence (VR=SQ) recursion — so PHI nested inside sequences (e.g.
 *     ReferencedPatientSequence) gets blanked too — only works for
 *     Explicit VR, since Implicit VR carries no VR byte and there is no
 *     data dictionary here to infer it. Implicit-VR files are still safe
 *     (top-level PHI tags + all private tags are blanked, and undefined
 *     length sequences are rejected outright) but nested PHI inside a
 *     defined-length implicit-VR sequence would not be caught. This is a
 *     best-effort scrub, not a certified de-identification tool.
 *
 * Two-phase API: analyzeFile() parses + validates a file and collects the
 * PHI/private tag ranges to blank (tag/VR/length structure, and therefore
 * all byte offsets, are left untouched) without mutating anything yet, so a
 * pre-upload summary can be shown; finalizeFile() then applies those ranges
 * and returns the anonymized Blob.
 */
const DicomAnonymize = (function () {
  const LE = true;

  // Explicit VR codes that use a 4-byte length field (with 2 reserved bytes
  // after the VR code) instead of a 2-byte length field.
  const LONG_VR = new Set(['OB', 'OW', 'OF', 'SQ', 'UT', 'UN', 'OD', 'OL', 'OV', 'SV', 'UV', 'UC', 'UR']);

  function tagKey(group, element) {
    return (group << 16) | element;
  }

  // PS3.15 Basic Confidentiality Profile subset: tags that can identify a
  // patient, referring/performing staff, or the originating institution.
  // Single source of truth for both the blanking logic below and the
  // "which tags get removed" help panel (see upload.js).
  const PHI_TAG_INFO = [
    { group: 0x0008, element: 0x0012, name: 'Instance Creation Date' },
    { group: 0x0008, element: 0x0013, name: 'Instance Creation Time' },
    { group: 0x0008, element: 0x0020, name: 'Study Date' },
    { group: 0x0008, element: 0x0021, name: 'Series Date' },
    { group: 0x0008, element: 0x0022, name: 'Acquisition Date' },
    { group: 0x0008, element: 0x0023, name: 'Content Date' },
    { group: 0x0008, element: 0x0030, name: 'Study Time' },
    { group: 0x0008, element: 0x0031, name: 'Series Time' },
    { group: 0x0008, element: 0x0032, name: 'Acquisition Time' },
    { group: 0x0008, element: 0x0033, name: 'Content Time' },
    { group: 0x0008, element: 0x0050, name: 'Accession Number' },
    { group: 0x0008, element: 0x0080, name: 'Institution Name' },
    { group: 0x0008, element: 0x0081, name: 'Institution Address' },
    { group: 0x0008, element: 0x0090, name: 'Referring Physician Name' },
    { group: 0x0008, element: 0x1010, name: 'Station Name' },
    { group: 0x0008, element: 0x1048, name: 'Physician(s) of Record' },
    { group: 0x0008, element: 0x1050, name: 'Performing Physician Name' },
    { group: 0x0008, element: 0x1070, name: 'Operators Name' },
    { group: 0x0010, element: 0x0010, name: 'Patient Name' },
    { group: 0x0010, element: 0x0020, name: 'Patient ID' },
    { group: 0x0010, element: 0x0030, name: 'Patient Birth Date' },
    { group: 0x0010, element: 0x0032, name: 'Patient Birth Time' },
    { group: 0x0010, element: 0x0040, name: 'Patient Sex' },
    { group: 0x0010, element: 0x1000, name: 'Other Patient IDs' },
    { group: 0x0010, element: 0x1001, name: 'Other Patient Names' },
    { group: 0x0010, element: 0x1010, name: 'Patient Age' },
    { group: 0x0010, element: 0x1040, name: 'Patient Address' },
    { group: 0x0010, element: 0x2154, name: 'Patient Telephone Numbers' },
    { group: 0x0010, element: 0x4000, name: 'Patient Comments' },
  ];
  const PHI_TAGS = new Set(PHI_TAG_INFO.map((t) => tagKey(t.group, t.element)));

  // Tags the analysis pipeline / preview needs to read (never blanked).
  const TAG_ROWS = tagKey(0x0028, 0x0010);
  const TAG_COLUMNS = tagKey(0x0028, 0x0011);
  const TAG_SERIES_UID = tagKey(0x0020, 0x000e);
  const TAG_SERIES_DESC = tagKey(0x0008, 0x103e);
  const TAG_SERIES_NUMBER = tagKey(0x0020, 0x0011);
  const TAG_INSTANCE_NUMBER = tagKey(0x0020, 0x0013);
  const TAG_BITS_ALLOCATED = tagKey(0x0028, 0x0100);
  const TAG_PIXEL_DATA = tagKey(0x7fe0, 0x0010);

  function readString(bytes, offset, length) {
    let s = '';
    for (let i = 0; i < length; i++) {
      const c = bytes[offset + i];
      if (c === 0) break;
      s += String.fromCharCode(c);
    }
    return s.trim();
  }

  function blankRange(bytes, offset, length) {
    for (let i = 0; i < length; i++) bytes[offset + i] = 0x20; // space-fill
  }

  // Parses + validates a file and collects everything needed to render a
  // pre-upload summary (series grouping, slice counts, thumbnail), WITHOUT
  // mutating any bytes yet. Call finalizeFile() on the result to actually
  // blank PHI and produce the upload Blob -- this avoids a second full parse
  // pass for files the user hasn't confirmed uploading yet.
  async function analyzeFile(file) {
    const buffer = await file.arrayBuffer();
    const view = new DataView(buffer);
    const bytes = new Uint8Array(buffer);

    if (buffer.byteLength < 132) {
      throw new Error(`${file.name}: not a DICOM file (too small)`);
    }
    const magic = String.fromCharCode(bytes[128], bytes[129], bytes[130], bytes[131]);
    if (magic !== 'DICM') {
      throw new Error(`${file.name}: not a DICOM Part10 file (missing "DICM" marker)`);
    }

    // --- File Meta group (0002,eeee) is always Explicit VR Little Endian ---
    let offset = 132;
    let transferSyntaxUID = '';
    while (offset + 8 <= buffer.byteLength) {
      const group = view.getUint16(offset, LE);
      if (group !== 0x0002) break;
      const element = view.getUint16(offset + 2, LE);
      const vr = String.fromCharCode(bytes[offset + 4], bytes[offset + 5]);
      let length, valueOffset;
      if (LONG_VR.has(vr)) {
        length = view.getUint32(offset + 8, LE);
        valueOffset = offset + 12;
      } else {
        length = view.getUint16(offset + 6, LE);
        valueOffset = offset + 8;
      }
      if (element === 0x0010) {
        transferSyntaxUID = readString(bytes, valueOffset, length).replace(/\0/g, '');
      }
      offset = valueOffset + length;
    }

    let explicitVR;
    if (transferSyntaxUID === '1.2.840.10008.1.2') {
      explicitVR = false; // Implicit VR Little Endian
    } else if (transferSyntaxUID === '1.2.840.10008.1.2.1' || transferSyntaxUID === '') {
      explicitVR = true; // Explicit VR Little Endian
    } else {
      throw new Error(
        `${file.name}: unsupported transfer syntax (${transferSyntaxUID || 'unknown'}). ` +
        'Please export as uncompressed DICOM (Explicit or Implicit VR Little Endian).'
      );
    }

    const info = {
      rows: null,
      cols: null,
      seriesInstanceUID: null,
      seriesDescription: '',
      seriesNumber: '',
      instanceNumber: null,
      bitsAllocated: null,
      pixelDataOffset: null,
      pixelDataLength: null,
    };

    const blankRanges = [];

    // Walks [start, end), collecting PHI/private tag value ranges to blank
    // later and recording tags of interest. Recurses into SQ elements
    // (Explicit VR only).
    function walk(start, end) {
      let pos = start;
      while (pos + 8 <= end) {
        const group = view.getUint16(pos, LE);
        const element = view.getUint16(pos + 2, LE);
        let vr = null, length, headerLen;

        if (group === 0xfffe) {
          // Item / Item Delimitation / Sequence Delimitation: always the
          // 8-byte "implicit style" header, regardless of transfer syntax.
          length = view.getUint32(pos + 4, LE);
          headerLen = 8;
        } else if (explicitVR) {
          vr = String.fromCharCode(bytes[pos + 4], bytes[pos + 5]);
          if (LONG_VR.has(vr)) {
            length = view.getUint32(pos + 8, LE);
            headerLen = 12;
          } else {
            length = view.getUint16(pos + 6, LE);
            headerLen = 8;
          }
        } else {
          length = view.getUint32(pos + 4, LE);
          headerLen = 8;
        }

        if (length === 0xffffffff) {
          throw new Error(
            `${file.name}: unsupported DICOM encoding (undefined-length element at ` +
            `(${group.toString(16)},${element.toString(16)})). Please export as uncompressed, ` +
            'non-streamed DICOM.'
          );
        }

        const valueStart = pos + headerLen;
        if (valueStart + length > buffer.byteLength) {
          throw new Error(`${file.name}: malformed DICOM file (element runs past end of file)`);
        }

        if (group === 0xfffe && element === 0xe000) {
          // Sequence Item: recurse into its nested dataset.
          walk(valueStart, valueStart + length);
          pos = valueStart + length;
          continue;
        }

        if (explicitVR && vr === 'SQ') {
          walk(valueStart, valueStart + length);
          pos = valueStart + length;
          continue;
        }

        const key = tagKey(group, element);
        if (key === TAG_ROWS) info.rows = view.getUint16(valueStart, LE);
        else if (key === TAG_COLUMNS) info.cols = view.getUint16(valueStart, LE);
        else if (key === TAG_SERIES_UID) info.seriesInstanceUID = readString(bytes, valueStart, length);
        else if (key === TAG_SERIES_DESC) info.seriesDescription = readString(bytes, valueStart, length);
        else if (key === TAG_SERIES_NUMBER) info.seriesNumber = readString(bytes, valueStart, length);
        else if (key === TAG_INSTANCE_NUMBER) info.instanceNumber = parseInt(readString(bytes, valueStart, length), 10);
        else if (key === TAG_BITS_ALLOCATED) info.bitsAllocated = view.getUint16(valueStart, LE);
        else if (key === TAG_PIXEL_DATA) {
          info.pixelDataOffset = valueStart;
          info.pixelDataLength = length;
        }

        if (PHI_TAGS.has(key) || group % 2 === 1) {
          // Standard PHI tags and every private (odd group number) tag.
          blankRanges.push([valueStart, length]);
        }

        pos = valueStart + length;
      }
    }

    walk(offset, buffer.byteLength);

    if (!info.seriesInstanceUID) {
      throw new Error(`${file.name}: missing SeriesInstanceUID, cannot group into a series`);
    }
    if (info.instanceNumber === null || Number.isNaN(info.instanceNumber)) {
      throw new Error(`${file.name}: missing InstanceNumber, cannot order slices`);
    }

    let thumbnailDataUrl = null;
    if (info.pixelDataOffset !== null && info.rows && info.cols) {
      thumbnailDataUrl = renderThumbnail(bytes, info);
    }

    return {
      fileName: file.name,
      buffer,
      bytes,
      blankRanges,
      seriesInstanceUID: info.seriesInstanceUID,
      seriesDescription: info.seriesDescription,
      seriesNumber: info.seriesNumber,
      instanceNumber: info.instanceNumber,
      rows: info.rows,
      cols: info.cols,
      thumbnailDataUrl,
    };
  }

  // Applies the blank ranges collected by analyzeFile() and returns the
  // anonymized file ready to upload. Cheap: no re-parsing, just overwriting
  // the already-located byte ranges.
  function finalizeFile(analysis) {
    for (const [offset, length] of analysis.blankRanges) {
      blankRange(analysis.bytes, offset, length);
    }
    return new Blob([analysis.buffer], { type: 'application/dicom' });
  }

  function renderThumbnail(bytes, info) {
    try {
      const pixelCount = info.rows * info.cols;
      let samples;
      if (info.bitsAllocated === 8) {
        samples = bytes.subarray(info.pixelDataOffset, info.pixelDataOffset + pixelCount);
      } else {
        samples = new Uint16Array(pixelCount);
        const view = new DataView(bytes.buffer, info.pixelDataOffset, pixelCount * 2);
        for (let i = 0; i < pixelCount; i++) samples[i] = view.getUint16(i * 2, true);
      }
      let min = Infinity, max = -Infinity;
      for (let i = 0; i < pixelCount; i++) {
        if (samples[i] < min) min = samples[i];
        if (samples[i] > max) max = samples[i];
      }
      const range = Math.max(1, max - min);

      const canvas = document.createElement('canvas');
      canvas.width = info.cols;
      canvas.height = info.rows;
      const ctx = canvas.getContext('2d');
      const imageData = ctx.createImageData(info.cols, info.rows);
      for (let i = 0; i < pixelCount; i++) {
        const v = Math.round(((samples[i] - min) / range) * 255);
        imageData.data[i * 4] = v;
        imageData.data[i * 4 + 1] = v;
        imageData.data[i * 4 + 2] = v;
        imageData.data[i * 4 + 3] = 255;
      }
      ctx.putImageData(imageData, 0, 0);
      return canvas.toDataURL('image/png');
    } catch (e) {
      return null; // thumbnail is a nice-to-have; never block the upload over it
    }
  }

  return { analyzeFile, finalizeFile, PHI_TAG_INFO };
})();
