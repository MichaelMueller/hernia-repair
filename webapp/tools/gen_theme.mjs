import {
  Hct,
  TonalPalette,
  DynamicScheme,
  Variant,
  MaterialDynamicColors,
  hexFromArgb,
  argbFromHex,
} from '@material/material-color-utilities';
import fs from 'node:fs';

// mbits.info brand colors, sampled live from computed styles on the real
// site (no brand guide exists in the repo): gold/amber CTA + logo accent as
// primary, teal secondary-button accent as secondary. Using both (instead of
// letting the single-seed tonal-spot algorithm invent an unrelated secondary
// hue) keeps the generated theme visibly tied to the real mbits palette.
const PRIMARY_HEX = '#FAC73C';
const SECONDARY_HEX = '#15779B';

const ROLES = [
  'primary', 'onPrimary', 'primaryContainer', 'onPrimaryContainer',
  'secondary', 'onSecondary', 'secondaryContainer', 'onSecondaryContainer',
  'tertiary', 'onTertiary', 'tertiaryContainer', 'onTertiaryContainer',
  'error', 'onError', 'errorContainer', 'onErrorContainer',
  'background', 'onBackground',
  'surface', 'onSurface', 'surfaceVariant', 'onSurfaceVariant',
  'surfaceDim', 'surfaceBright',
  'surfaceContainerLowest', 'surfaceContainerLow', 'surfaceContainer',
  'surfaceContainerHigh', 'surfaceContainerHighest',
  'outline', 'outlineVariant', 'shadow', 'scrim',
  'inverseSurface', 'inverseOnSurface', 'inversePrimary',
];

function schemeToVars(scheme) {
  const lines = [];
  for (const role of ROLES) {
    const dynamicColor = MaterialDynamicColors[role];
    const argb = dynamicColor.getArgb(scheme);
    const kebab = role.replace(/([A-Z])/g, '-$1').toLowerCase();
    lines.push(`  --md-sys-color-${kebab}: ${hexFromArgb(argb)};`);
  }
  return lines.join('\n');
}

const primaryHct = Hct.fromInt(argbFromHex(PRIMARY_HEX));
const secondaryHct = Hct.fromInt(argbFromHex(SECONDARY_HEX));

// Cool, low-chroma blue-gray neutral hue -- overriding the algorithm's
// default neutral/neutral-variant derivation (which, seeded from the warm
// gold primary, produces warm brownish backgrounds/surfaces). A crisp cool
// gray reads as a more technical/tool-like UI while the gold/teal accents
// stay exactly as sampled from the brand.
const NEUTRAL_HUE = 250;

// Base each scheme on the primary (gold) seed for the tonal-spot tertiary
// derivation, but override secondary (real teal accent) and neutral/
// neutral-variant (cool gray) so nothing "unrelated-brown" leaks in from
// the single-seed algorithm's defaults.
function buildScheme(isDark) {
  return new DynamicScheme({
    sourceColorHct: primaryHct,
    variant: Variant.TONAL_SPOT,
    contrastLevel: 0.0,
    isDark,
    secondaryPalette: TonalPalette.fromHueAndChroma(secondaryHct.hue, Math.max(secondaryHct.chroma, 24)),
    neutralPalette: TonalPalette.fromHueAndChroma(NEUTRAL_HUE, 4),
    neutralVariantPalette: TonalPalette.fromHueAndChroma(NEUTRAL_HUE, 8),
  });
}

const lightScheme = buildScheme(false);
const darkScheme = buildScheme(true);

const css = `/*
 * M3 color tokens generated from the mbits.info brand accent color
 * (primary ${PRIMARY_HEX}, secondary ${SECONDARY_HEX}, sampled from the live
 * site's CTA buttons/logo) via
 * @material/material-color-utilities' SchemeTonalSpot algorithm — the same
 * algorithm Material Theme Builder uses. Regenerate with
 * webapp/tools/gen_theme.mjs if the seed color ever changes.
 */
:root {
${schemeToVars(lightScheme)}
}

@media (prefers-color-scheme: dark) {
  :root {
${schemeToVars(darkScheme)}
  }
}

:root[data-theme="dark"] {
${schemeToVars(darkScheme)}
}

:root[data-theme="light"] {
${schemeToVars(lightScheme)}
}
`;

fs.writeFileSync('m3-theme.css', css);
console.log('wrote m3-theme.css,', css.length, 'bytes');
