# Vendored libraries

Every page loads Primer CSS from here, and the charts (`dashboard.html`) load ECharts, so a visitor's browser makes no request to another site.

| File | Library | Version | Licence | Source |
|---|---|---|---|---|
| `primer-21.5.1.css` | Primer CSS, GitHub's design system | 21.5.1 | MIT (`primer-LICENSE.txt`) | <https://cdn.jsdelivr.net/npm/@primer/css@21.5.1/dist/primer.css> |
| `echarts-6.1.0.min.js` | Apache ECharts | 6.1.0 | Apache-2.0 (`echarts-LICENSE.txt`, `echarts-NOTICE.txt`) | <https://cdn.jsdelivr.net/npm/echarts@6.1.0/dist/echarts.min.js> |
| `../../src/sanctions_lag/icons.py` | Octicons, GitHub's icons (only the ones used, inside the pages) | 19 | MIT (`octicons-LICENSE.txt`) | <https://www.npmjs.com/package/@primer/octicons> |

SHA-256, to check a copy against its source:

```
5ebf0fe11b7a06f5b6b0cb654fe864047f504c9753d34d7df682430455a4e360  primer-21.5.1.css
b66b25aeb4df84e33199dc21694014d336d222cbd9deb0e5a7c14bd6aa0d0fd0  echarts-6.1.0.min.js
```

Primer CSS 21 is used rather than 22 because 22 no longer ships the Box, Label, flash and Subhead components.
