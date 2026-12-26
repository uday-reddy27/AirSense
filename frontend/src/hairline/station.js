/**
 * Station: a tiled ground plate with five monitoring posts. The post nearest
 * the pointer rises and takes the bright stroke; the others stay low.
 */
import HL from "./kernel";

const { Cam, clamp, facing, fit, proj, unproj, prism, rings, solid, put, mk, poly, seg, pointer, register, disposer, spring, stepS } = HL;

const N = 4, T = 30, POSTS = [[14, 20], [88, 14], [56, 62], [18, 100], [102, 92]], REST = 2;

export default function mount({ stage, svg, read }, value) {
  const bag = disposer();
  let rise = value, at = REST, hovering = false;
  const S = N * T, C = Cam(45, 0.5, 1.5);
  fit(C, [[0, 0, -6], [S, 0, -6], [0, S, -6], [S, S, -6], [0, 0, 80], [S, S, 80]], 200, 172);
  const P = proj(C), front = facing(C);
  const g = mk("g", {}, svg);
  const [ring, inner] = rings(0, 0, S, S, 8, 1.6);
  put(solid(g), prism(P, front, ring, inner, -6, 0));
  for (let i = 1; i < N; i++) mk("path", { d: seg(P(i * T, 6, 0), P(i * T, S - 6, 0)) + seg(P(6, i * T, 0), P(S - 6, i * T, 0)), class: "nf lo" }, g);

  // back to front, so nearer posts cover farther ones
  const posts = POSTS.map(([x, y], i) => ({ x, y, i, z: spring(i === REST ? 40 : 22) })).sort((a, b) => a.x + a.y - b.x - b.y);
  for (const p of posts) {
    const grp = mk("g", {}, g);
    p.base = solid(grp); p.mast = solid(grp); p.head = solid(grp); p.cap = solid(grp);
    put(p.base, prism(P, front, ...rings(p.x - 9, p.y - 9, p.x + 9, p.y + 9, 4, 1), 0, 3));
    p.louvres = mk("path", { class: "nf lo" }, grp);
  }
  const draw = (p) => {
    const h = p.z.x;
    put(p.mast, prism(P, front, ...rings(p.x - 2, p.y - 2, p.x + 2, p.y + 2, 2, 0.6), 3, h));
    put(p.head, prism(P, front, ...rings(p.x - 7, p.y - 7, p.x + 7, p.y + 7, 4, 1), h, h + 14));
    put(p.cap, prism(P, front, ...rings(p.x - 9, p.y - 9, p.x + 9, p.y + 9, 5, 1), h + 14, h + 17));
    p.louvres.setAttribute("d", [4, 7, 10].map((v) => seg(P(p.x - 4, p.y + 7, h + v), P(p.x + 4, p.y + 7, h + v))).join(""));
  };
  const paint = () => {
    for (const p of posts) {
      const on = p.i === at;
      p.z.t = on ? clamp(22 + rise, 22, 60) : 22;
      for (const k of ["mast", "head", "cap"]) p[k].sil.classList.toggle("hi", on);
    }
    read.textContent = hovering ? "station " + (at + 1) : "rest";
  };
  const loop = register(stage, (dt) => {
    let moving = false;
    for (const p of posts) { if (stepS(p.z, dt)) moving = true; draw(p); }
    return moving;
  });
  bag.add(loop.unregister);
  const go = (i, h) => { at = i; hovering = h; paint(); loop.wake(); };
  bag.add(pointer(stage, {
    // picked on the ground plane against post positions, which never move
    move: ([sx, sy]) => {
      const [wx, wy] = unproj(C, sx, sy, 0);
      let best = 0;
      POSTS.forEach(([x, y], i) => { if (Math.hypot(x - wx, y - wy) < Math.hypot(POSTS[best][0] - wx, POSTS[best][1] - wy)) best = i; });
      go(best, true);
    },
    leave: () => go(REST, false),
  }));
  posts.forEach(draw); paint();
  bag.add(() => g.remove());
  return { set: (v) => { rise = v; paint(); loop.wake(); }, destroy: bag.dispose };
}

