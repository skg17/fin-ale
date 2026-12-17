export const $ = (id) => document.getElementById(id);

// Text from a server is only ever added as text, never as HTML.
export function el(tag, properties = {}, ...children) {
  const node = Object.assign(document.createElement(tag), properties);
  node.append(...children);
  return node;
}

export function say(box, message) {
  box.textContent = message;
  box.hidden = !message;
}
