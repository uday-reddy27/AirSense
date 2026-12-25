import { useEffect, useRef, useState } from "react";

/** A number that lights up briefly when a new reading changes it. */
export default function Live({ value, className = "", style }) {
  const before = useRef(value);
  const [dir, setDir] = useState("");
  useEffect(() => {
    const was = before.current;
    before.current = value;
    if (was == null || value == null || was === value) return;
    setDir(value > was ? "rose" : "fell");
    const id = setTimeout(() => setDir(""), 2500);
    return () => clearTimeout(id);
  }, [value]);
  return <span className={`${className} ${dir}`} style={style}>{value ?? "–"}</span>;
}
