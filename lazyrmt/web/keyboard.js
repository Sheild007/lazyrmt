// Mirrors what is typed into a field on the phone onto the laptop.
//
// Phone keyboards do not report reliable key presses (Android sends keycode
// 229 for most of them), so the field's contents are compared before and after
// each change, which also covers autocorrect, swipe typing and dictation.

// An invisible first character. Without it, backspace in an empty field would
// change nothing and the laptop would never hear about it.
export const SENTINEL = "​";
// The laptop refuses longer edits in one message.
const CHUNK = 1000;

const segmenter = new Intl.Segmenter();
// Backspace on the laptop removes a whole visible character, so edits are
// counted in graphemes, not UTF-16 units.
const graphemes = (text) => Array.from(segmenter.segment(text), (part) => part.segment);

// Describe the change as "delete this many from the end, then type this".
export function edit(before, after) {
  const old = graphemes(before);
  const next = graphemes(after);
  let same = 0;
  while (same < old.length && same < next.length && old[same] === next[same]) same++;
  return { same, backspace: old.length - same, insert: next.slice(same).join("") };
}

function keyName(character) {
  if (/^[a-z0-9]$/i.test(character)) return character.toLowerCase();
  return { " ": "space", "\n": "enter", "\t": "tab" }[character];
}

export class TypingSession {
  constructor(send) {
    this.send = send;
    this.modifiers = new Set();
    this.value = SENTINEL;
  }

  // Takes the field's new contents and returns what it should now show.
  change(value) {
    let { same, backspace, insert } = edit(this.value, value);
    // If the sentinel itself was replaced, it is counted but is not on the laptop.
    if (same === 0 && backspace > 1) backspace--;
    insert = insert.replaceAll(SENTINEL, "");

    if (this.modifiers.size) {
      const name = backspace === 0 && keyName(insert);
      if (name) {
        this.send({ t: "key", keys: [...this.modifiers, name] });
        this.modifiers.clear();
        return this.value; // a shortcut leaves no text behind
      }
      this.modifiers.clear();
    }

    const characters = Array.from(insert);
    if (backspace || characters.length) {
      for (let start = 0; start === 0 || start < characters.length; start += CHUNK) {
        this.send({
          t: "text",
          backspace: start === 0 ? backspace : 0,
          insert: characters.slice(start, start + CHUNK).join(""),
        });
      }
    }
    // After Enter the laptop is on a new line; start the field afresh.
    if (insert.includes("\n")) return this.reset();
    this.value = value.startsWith(SENTINEL) ? value : SENTINEL + value.replaceAll(SENTINEL, "");
    return this.value;
  }

  press(name) {
    this.send({ t: "key", keys: [...this.modifiers, name] });
    this.modifiers.clear();
    // The cursor on the laptop may have moved, so earlier text is forgotten.
    return this.reset();
  }

  toggle(modifier) {
    if (!this.modifiers.delete(modifier)) this.modifiers.add(modifier);
  }

  reset() {
    this.value = SENTINEL;
    return this.value;
  }
}

export function attachKeyboard({ sheet, field, send, tick }) {
  const session = new TypingSession(send);
  const title = sheet.querySelector("h2");
  let searching = false;

  const show = (value) => {
    if (field.value !== value) field.value = value;
    // Only while typing: iOS focuses a field whose selection is set, which would
    // open the keyboard when a key outside the sheet is pressed.
    if (document.activeElement === field) field.setSelectionRange(value.length, value.length);
    for (const button of document.querySelectorAll("[data-mod]")) {
      button.setAttribute("aria-pressed", session.modifiers.has(button.dataset.mod));
    }
  };

  const close = () => {
    sheet.classList.remove("open");
    field.blur();
    session.modifiers.clear();
  };

  field.addEventListener("input", () => {
    // Pressing return in a search opens the result, so the sheet has done its job.
    const submitted = searching && field.value.includes("\n");
    show(session.change(field.value));
    if (submitted) close();
  });

  sheet.querySelector("#search-enter").addEventListener("click", () => {
    tick();
    show(session.press("enter"));
    close();
  });
  sheet.querySelector("#search-web").addEventListener("click", () => {
    const query = field.value.replaceAll(SENTINEL, "").trim();
    if (!query) return field.focus();
    tick();
    send({ t: "web_search", query });
    close();
  });

  for (const button of document.querySelectorAll("[data-key], [data-mod]")) {
    // Keeps focus in the field, otherwise the phone keyboard closes.
    button.addEventListener("pointerdown", (event) => event.preventDefault());
    button.addEventListener("click", () => {
      tick();
      if (button.dataset.mod) {
        session.toggle(button.dataset.mod);
        show(session.value);
      } else {
        show(session.press(button.dataset.key));
      }
    });
  }

  // iOS draws its keyboard over the page, so the sheet is lifted above it.
  const place = () => {
    const view = window.visualViewport;
    const covered = window.innerHeight - view.height - view.offsetTop;
    sheet.style.bottom = `${Math.max(0, covered)}px`;
    sheet.style.maxHeight = `${view.height}px`;
  };
  window.visualViewport?.addEventListener("resize", place);
  window.visualViewport?.addEventListener("scroll", place);

  return {
    // Must be called straight from a tap: iOS only opens its keyboard then.
    open({ search = false } = {}) {
      searching = search;
      sheet.classList.toggle("searching", search);
      title.textContent = search ? "Search the laptop" : "Type on the laptop";
      sheet.classList.add("open");
      show(session.reset());
      field.focus();
      show(session.value); // now focused, so the cursor goes to the end
    },
    close,
  };
}
