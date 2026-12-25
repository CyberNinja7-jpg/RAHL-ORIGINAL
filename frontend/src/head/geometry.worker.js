import { buildHead } from "./geometry.js";

self.onmessage = (e) => {
  const head = buildHead(e.data);
  self.postMessage(head, [
    head.position.buffer, head.normal.buffer, head.index.buffer,
    head.points.buffer, head.pointNormals.buffer, head.pointData.buffer
  ]);
};
