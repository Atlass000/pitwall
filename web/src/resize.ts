/** Report the size of these elements now and after every change, one frame later. Drawing again inside the notice itself can change the size once more, which browsers report as an error. */
export function onResize(nodes: Element[], tell: (size: DOMRectReadOnly) => void) {
  let frame = 0
  const o = new ResizeObserver((all) => {
    const size = all[all.length - 1].contentRect
    cancelAnimationFrame(frame)
    frame = requestAnimationFrame(() => tell(size))
  })
  nodes.forEach((n) => o.observe(n))
  return () => { cancelAnimationFrame(frame); o.disconnect() }
}
