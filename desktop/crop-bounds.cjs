// Pointer coordinates are relative to the overlay content in DIPs.
function cropBounds(display, content, box, physicalDisplay) {
  const bounds = display.bounds;
  const scale = display.scaleFactor;
  if (!box || !Number.isFinite(scale) || scale <= 0 ||
      !["x", "y", "width", "height"].every(key => Number.isInteger(box[key])) ||
      box.width < 24 || box.height < 24 || box.x < 0 || box.y < 0 ||
      box.x + box.width > content.width || box.y + box.height > content.height)
    throw Error("Select a chart area at least 24 by 24 pixels inside one display.");
  const x = content.x - bounds.x + box.x;
  const y = content.y - bounds.y + box.y;
  if (x < 0 || y < 0 || x + box.width > bounds.width || y + box.height > bounds.height)
    throw Error("Selection crosses displays. Select the chart again.");
  // Convert both edges relative to the same native origin, including negative origins.
  const edge = (offset, size) => Math.min(size, Math.round(offset * scale));
  const left = edge(x, physicalDisplay.width), top = edge(y, physicalDisplay.height);
  return {
    x: physicalDisplay.x + left, y: physicalDisplay.y + top,
    width: edge(x + box.width, physicalDisplay.width) - left,
    height: edge(y + box.height, physicalDisplay.height) - top,
  };
}
module.exports = { cropBounds };
