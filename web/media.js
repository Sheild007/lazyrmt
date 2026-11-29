// The "now playing" screen.

// While the knob is being dragged, reports are ignored for this long after its
// last movement. Not indefinite: no "change" event follows a drag that ends
// where it began.
const DRAG_MS = 4000;
// After seeking, reports from the laptop are ignored this long so the knob does
// not jump back to the old position.
const SETTLE_MS = 1200;

export function formatTime(seconds) {
  const total = Math.max(0, Math.floor(seconds));
  const hours = Math.floor(total / 3600);
  const minutes = Math.floor(total / 60) % 60;
  const two = (n) => String(n).padStart(2, "0");
  return hours ? `${hours}:${two(minutes)}:${two(total % 60)}` : `${minutes}:${two(total % 60)}`;
}

// Stays on the player the user picked; otherwise the first, which the laptop
// lists as the one that is playing.
export function choosePlayer(players, chosen) {
  return players.find((player) => player.id === chosen) ?? players[0] ?? null;
}

export function attachMedia(root, send, tick) {
  const find = (name) => root.querySelector(`[data-now="${name}"]`);
  const art = find("art");
  const position = find("position");
  let players = [];
  let chosen = null;
  let current = null;
  let holdUntil = 0;
  let listed = "";

  const showTimes = (seconds) => {
    position.value = seconds;
    position.style.setProperty("--level", `${(seconds / (current.length || 1)) * 100}%`);
    find("elapsed").textContent = formatTime(seconds);
    find("remaining").textContent = `−${formatTime(current.length - seconds)}`;
  };

  const showPlayers = () => {
    const box = find("players");
    box.hidden = players.length < 2;
    const ids = players.map((player) => player.id).join();
    if (ids !== listed) {
      listed = ids;
      box.replaceChildren(
        ...players.map((player) => {
          const button = document.createElement("button");
          button.textContent = player.name;
          button.dataset.player = player.id;
          button.addEventListener("click", () => {
            tick();
            chosen = player.id;
            holdUntil = 0;
            draw();
          });
          return button;
        }),
      );
    }
    for (const button of box.children) {
      button.setAttribute("aria-selected", button.dataset.player === current?.id);
    }
  };

  const draw = () => {
    current = choosePlayer(players, chosen);
    showPlayers();
    find("title").textContent = current ? current.title || current.name : "Nothing is playing";
    find("artist").textContent = current?.artist ?? "";

    const source = current?.art ?? "";
    if (art.getAttribute("src") !== source) {
      art.hidden = !source;
      if (source) art.src = source;
      else art.removeAttribute("src");
    }

    for (const button of root.querySelectorAll("[data-media]")) {
      const action = button.dataset.media;
      button.disabled =
        !current ||
        (action === "next" && !current.can_next) ||
        (action === "previous" && !current.can_previous);
    }
    root
      .querySelector('[data-media="play_pause"] use')
      .setAttribute("href", `static/icons.svg#${current?.playing ? "pause" : "play"}`);

    find("progress").classList.toggle("unavailable", !current?.can_seek);
    if (!current || performance.now() < holdUntil) return;
    position.max = Math.max(1, Math.floor(current.length));
    showTimes(Math.min(current.position, current.length));
  };

  art.addEventListener("error", () => (art.hidden = true));

  for (const button of root.querySelectorAll("[data-media]")) {
    button.addEventListener("click", () => {
      tick();
      send({ t: "media", player: current.id, action: button.dataset.media });
    });
  }

  position.addEventListener("input", () => {
    holdUntil = performance.now() + DRAG_MS;
    showTimes(Number(position.value));
  });
  position.addEventListener("change", () => {
    if (!current) return; // the player quit during the drag
    holdUntil = performance.now() + SETTLE_MS;
    send({ t: "seek", player: current.id, position: Number(position.value) });
  });

  return {
    render(list) {
      players = list ?? [];
      draw();
    },
  };
}
