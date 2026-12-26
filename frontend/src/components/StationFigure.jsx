import { useEffect, useRef } from "react";
import mount from "../hairline/station";

/** Decorative: monitoring posts on a tiled map; the one under the pointer rises. */
export default function StationFigure() {
  const stage = useRef(null);
  useEffect(() => {
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("viewBox", "0 0 400 320");
    stage.current.appendChild(svg);
    const figure = mount({ stage: stage.current, svg, read: {} }, 18);
    return () => { figure.destroy(); svg.remove(); };
  }, []);
  return <div ref={stage} className="figure" aria-hidden="true" />;
}
