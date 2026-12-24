"use client";

import { useEffect, useRef } from "react";

// Film grain over the whole site. The noise is drawn once (half resolution, stretched by CSS) and a CSS animation
// moves it around in steps, which looks alive at no cost. Redrawing every pixel on every frame, as before, kept
// phones busy the whole visit.
export default function GrainCanvas() {
  const ref = useRef<HTMLCanvasElement>(null);

  useEffect(() => {
    const canvas = ref.current;
    const ctx = canvas?.getContext("2d");
    if (!canvas || !ctx) return;

    function draw() {
      const width = Math.ceil((window.innerWidth * 1.2) / 2);
      const height = Math.ceil((window.innerHeight * 1.2) / 2);
      // the address bar of phones resizes the window while scrolling: keep the drawing if it still covers
      if (width <= canvas!.width && height <= canvas!.height && canvas!.dataset.drawn) return;
      canvas!.width = width;
      canvas!.height = height;
      canvas!.dataset.drawn = "1";
      const image = ctx!.createImageData(width, height);
      const pixels = new Uint32Array(image.data.buffer);
      for (let i = 0; i < pixels.length; i++) {
        const v = (Math.random() * 255) | 0;
        pixels[i] = 0xff000000 | (v << 16) | (v << 8) | v;
      }
      ctx!.putImageData(image, 0, 0);
    }

    draw();
    window.addEventListener("resize", draw);
    return () => window.removeEventListener("resize", draw);
  }, []);

  return <canvas id="grain-canvas" ref={ref} aria-hidden="true" />;
}
