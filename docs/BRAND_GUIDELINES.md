# Aarivyn brand guidelines: corporate identity on GitHub

These guidelines cover the parent Aarivyn identity as used on GitHub. Product identities (for example Aarivyn ACCESS) are separate and are not governed here.

## Identity

The corporate identity consists of:

- **The emblem**: a silver, faceted triangle with dark inner facets.
- **The wordmark**: AARIVYN in Aarivyn's own futuristic letterforms. Some renderings of the wordmark carry a small blue glint at the base of the V.
- **The descriptor**: RESEARCH · ENGINEERING · VENTURES
- **The punchline**: From Inquiry to Implementation.

The emblem and wordmark are artwork, not type. Never recreate the wordmark by typing "AARIVYN" in a font, and never redraw or trace the emblem.

### Source artwork

| File | Use |
| --- | --- |
| `branding/source/original-banner.jpg` | The supplied banner; source of every pixel of the emblem and wordmark in the animated banner. Preserved unmodified. |
| `branding/source/original-logo-square.jpg` | The supplied square logo; source of `profile/assets/aarivyn-logo.png`. Preserved unmodified. |

Both supplied files are compressed JPEGs: the banner is 1600×595 and its emblem is about 155 px wide. They are the best available masters, not ideal ones. When original high-resolution or vector artwork becomes available, add it to `branding/source/` and switch to it as described in [MAINTAINERS.md](MAINTAINERS.md#replacing-the-logo-with-a-vector-master).

The banner source also contains a faint grey smudge with ghosted older text to the left of the emblem, left over from an earlier edit. The renderer removes it from the animated banner. The source file keeps it, as supplied.

## Colour palette

Derived from the supplied artwork. These are the only colours of the parent identity.

| Name | Hex | Use |
| --- | --- | --- |
| Obsidian | `#040507` | Backgrounds |
| Graphite | `#2A2D31` | Secondary surfaces, rules |
| Silver | `#B9BEC5` | Descriptor, metallic detail |
| Off-white | `#E4E6E9` | Punchline, primary text on dark |
| Cold grey | `#8A9099` | Secondary text |
| Icy blue | `#7FB6CC` | Accent only: "Implementation.", rare highlights |

Icy blue is an accent. In the banner it marks one word and a small share of particles (about 2.5% of the field, plus two brief pulses). Do not use it for large areas.

Not part of the parent identity: warm gold (reserved for consideration by Aarivyn ACCESS), purple, gradients between unrelated hues, and neon or saturated colours.

## Typography

- **Descriptor and punchline:** Inter Light (`branding/fonts/Inter-Light.otf`, SIL Open Font License; licence alongside it).
- **Descriptor:** capitals, letter-spaced so that the line spans the silver rule exactly (currently about 0.22 em of tracking at 21 px on the 1600 px master), with the middots in their capital-height form.
- **Punchline:** sentence case, slightly tracked (0.012 em), centred on the rule, with "Implementation." in icy blue.
- **Documentation and README:** GitHub's own typography. Do not try to restyle it.

## Logo usage

- **Asset:** `profile/assets/aarivyn-logo.png`, the emblem above the wordmark on obsidian, extracted from the square source without its old tagline.
- **Clear space:** keep at least one quarter of the emblem's height free of other elements on every side.
- **Background:** use the logo on obsidian or a comparably dark, quiet background. The silver artwork loses definition on light backgrounds, so no light-background version is provided. If one is needed, it must come from the original vector master, not from this raster.
- **Minimum size:** the emblem should be at least 32 px tall on screen.

### Restrictions

Do not:

- Rotate, skew, stretch, mirror or change the proportions of the emblem or wordmark.
- Recolour them, add effects (glows, outlines, shadows), or animate them in any way.
- Change, respace or substitute the lettering.
- Place particles, text or other graphics over them.
- Combine them with product names or marks in a single lockup without approval.

## Animated banner behaviour

The banner is a living visualisation around a fixed identity:

- **Stationary identity.** The emblem, wordmark, rule, descriptor and punchline are identical in every frame. The validator enforces this pixel for pixel on the published GIF.
- **Protected area.** A halo following the letterforms keeps all moving light away from the lockup. There is no rectangular panel; the particle field continues up to the halo.
- **Motion.** The particles already in the artwork drift slowly along its milky band. Trajectories traced through a flow field carry particles from the wider field around the identity and through the hand into the sphere. The sphere turns slowly, with internal circulation and two faint orbits. The hand's particles shimmer in brightness only, so its geometry never changes.
- **Restraint.** There are no flashes, cuts, fades or pulsing of the identity. Average frame brightness varies by well under 1%.
- **Loop.** 10 seconds, 125 frames at 12.5 fps, seamless.
- **Reduced motion.** GitHub pauses animated images for viewers who have enabled reduced motion in their operating system or in GitHub's accessibility settings, and shows play controls. A static version is provided as `profile/assets/aarivyn-banner-static.png` for other contexts.

## Minimum readability

The banner is 1200×450. Its text scales with the width at which it is displayed:

| Display width | Descriptor cap height | Punchline cap height |
| --- | --- | --- |
| 1200 px (native) | 12 px | 15 px |
| 900 px | 9 px | 11 px |
| 800 px | 8 px | 10 px |
| 390 px (phone) | 4 px | 5 px |

Treat 8 px cap height as the minimum for comfortable reading, which corresponds to a display width of about 800 px. On phones the banner text is decorative rather than legible, so the README repeats the descriptor and punchline as real text directly beneath the banner. Do not remove that text.

## Approved wording

| Element | Text |
| --- | --- |
| Name | Aarivyn |
| Descriptor | RESEARCH · ENGINEERING · VENTURES (in the banner); Research. Engineering. Ventures. (in running text) |
| Punchline | From Inquiry to Implementation. |
| Progression | Inquiry → Research → Experimentation → Engineering → Validation → Application |

Retired, and not to be reused without approval: "Emerging Tech · Life Sciences · Nuclear Innovation", "Engineering the Impossible. Atom by Atom.", "Ideas to Real World".

Do not introduce further slogans.

## Parent identity and product identities

| | Parent (Aarivyn) | Products (for example ACCESS) |
| --- | --- | --- |
| Palette | Obsidian, graphite, silver, off-white, cold grey, icy blue | Own palette; ACCESS is considering warm gold |
| Mark | Emblem and AARIVYN wordmark | Product's own mark |
| Voice | Institutional, precise, understated | Set by the product |
| Where used | Organisation profile, organisation-wide documents | Product repositories and materials |

Product repositories may state that a product is developed by Aarivyn. They should not borrow the parent banner, palette or lockup as their own identity, and the parent identity should not adopt product colours.
