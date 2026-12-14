import { useLayoutEffect, useRef } from "react";

// Measure in SVG coordinates so that the fit survives pan, zoom and viewBox scaling.
export function GraphText({
  text,
  width,
  keepEnd = false,
  ...props
}: {
  text: string;
  width: number;
  keepEnd?: boolean;
  x: number;
  y: number;
  className?: string;
  textAnchor?: "middle" | "start" | "end";
}) {
  const ref = useRef<SVGTextElement>(null);
  useLayoutEffect(() => {
    const node = ref.current!;
    const chars = Array.from(text);
    function fit() {
      node.textContent = text;
      if (node.getComputedTextLength() <= width) return;
      let low = 0,
        high = chars.length;
      function truncate(length: number) {
        const tail = keepEnd ? Math.ceil(length * 0.6) : 0;
        return (
          chars.slice(0, length - tail).join("") +
          "…" +
          (tail ? chars.slice(-tail).join("") : "")
        );
      }
      while (low < high) {
        const mid = Math.ceil((low + high) / 2);
        node.textContent = truncate(mid);
        if (node.getComputedTextLength() <= width) low = mid;
        else high = mid - 1;
      }
      node.textContent = truncate(low);
    }
    fit();
    // A closed <details> initially reports zero for all SVG text lengths.
    const observer = new ResizeObserver(fit);
    observer.observe(node.ownerSVGElement!);
    return () => observer.disconnect();
  }, [text, width, keepEnd, props.className]);
  return <text ref={ref} {...props} />;
}
