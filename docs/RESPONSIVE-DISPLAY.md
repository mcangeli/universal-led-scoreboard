# Responsive display foundation (v1.2.0 development candidate)

The logical pixel grid is separate from physical matrix wiring. The existing
64×32 physical worker, renderer publication, settings, plugin contract and
rotation rules remain the baseline for this first increment. No GPIO settings
are written by either preview selector, and no service restart is required.

## Try it on a development board

1. In System → Software Updates, select the candidate branch
   `feature/1.2.0-responsive-display` (show all branches if needed).
2. Open the read-only Board view (`/board`). Choose Live board size, 64×32,
   128×32, 64×64 or 128×64. Switch between sharp pixels and LED diffusion.
3. In Colors, choose a resolution in MLB Color Preview and edit a color.
   Only that browser preview changes. Saving colors still uses the existing
   color-saving action, independently of the resolution.
4. Check the normal 64×32 board, live/idle rotation, and installed plugins.
   Do not reconfigure hardware to match the emulator.

## What the two previews mean

| Profile | Read-only board view for a legacy 64×32 frame | MLB Colors native template |
| --- | --- | --- |
| 64×32 | Exact published pixels | Unchanged classic layout |
| 128×32 | Centered, unscaled | Side-by-side game grid and details |
| 64×64 | Centered, unscaled | Stacked game grid and details |
| 128×64 | 2× whole-pixel scaling | Game grid, detail pane and optional player information |

The browser clearly identifies the fallback used. These are logical emulator
targets, not claims that different physical matrices are supported. The
live board preview reads the published frame without rendering or advancing the
scheduler a second time. Existing plugins remain API v1 and are not required
to change; their published legacy frame uses the same safe fallback. Static
plugin catalog PNGs are unaffected.

## Developer architecture

`display_layout.CanvasSize` bounds dimensions (256×128 maximum), while
`EMULATOR_PROFILES` whitelists the four selectable profiles. `LayoutContext`
offers named regions, anchors and measured, clipped 5×7 text. `fit_frame`
preserves aspect ratio, never crops, and refuses downscaling. The opt-in PPM
reader accepts explicit bounded logical dimensions; the physical reader
continues to reject anything except 64×32. The default frame JSON API is
unchanged; `/frame.json?resolution=128x32` adds layout/source metadata.
The authenticated MLB color preview endpoint accepts an optional
`preview_resolution` without saving it.

Native MLB Colors templates are the pilot, not deployment of the new layouts
to the production scheduler. Next: native clock/weather/news/alerts and sports
layouts, scrolling measurements, and a versioned opt-in plugin contract.
Physical geometry, logical resolution settings and hardware validation are
separate work. No central manager or cloud account is required; future local
multi-board management can use these explicit profiles and authenticated APIs.
