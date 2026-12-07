// Scroll position (in screens, 0 = hero) to what the 3D scene shows. The page's text reads the same
// numbers, so the counter and the picture never disagree.
const smooth = (a: number, b: number, x: number) => {
  const t = Math.min(Math.max((x - a) / (b - a), 0), 1);
  return t * t * (3 - 2 * t);
};

export function stages(p: number) {
  return {
    survive: 1 - smooth(0.45, 0.85, p) * (1 - smooth(1.15, 1.5, p)),
    split: smooth(1.55, 2.0, p),
    vanish: smooth(2.35, 2.8, p),
    appear: smooth(2.55, 3.0, p),
  };
}

export { smooth };
