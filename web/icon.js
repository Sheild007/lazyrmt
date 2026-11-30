// Swaps the icon inside a button, but only when it differs. State arrives from
// the laptop every second, and setting an external sprite reference again, even
// to the same value, makes iOS Safari redraw it, which shows as a flicker.
export function setIcon(button, name) {
  const use = button.querySelector("use");
  const href = `static/icons.svg#${name}`;
  if (use.getAttribute("href") !== href) use.setAttribute("href", href);
}
