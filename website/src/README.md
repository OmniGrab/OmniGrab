# Website motion sources

`main.js` (Lenis + GSAP ScrollTrigger/SplitText) and `scene.js` (Three.js hero) are bundled into `../js/`.

Rebuild after editing:

    npm i three@0.187.0 gsap@3.15.1 lenis@1.3.30 esbuild
    node src/build.mjs

Plain (non-module) scripts so the page also works when opened straight from disk (file://).
