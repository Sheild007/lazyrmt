// The app launcher screen.

// Names that start with what was typed come first, then names containing it.
export function matching(apps, query) {
  const wanted = query.trim().toLowerCase();
  const rank = (app) => app.name.toLowerCase().indexOf(wanted);
  return apps.filter((app) => rank(app) >= 0).sort((a, b) => Math.sign(rank(a)) - Math.sign(rank(b)));
}

export function attachApps(root, send, onLaunch) {
  const filter = root.querySelector("input");
  const grid = root.querySelector(".grid");
  const empty = root.querySelector(".empty");
  let apps = [];
  let loaded = false;

  const tile = (app) => {
    const button = document.createElement("button");
    button.dataset.app = app.id;
    const icon = document.createElement(app.icon ? "img" : "span");
    if (app.icon) {
      icon.src = app.icon;
      icon.alt = "";
      icon.loading = "lazy";
    } else {
      icon.textContent = app.name.slice(0, 1);
    }
    icon.className = "icon";
    const name = document.createElement("span");
    name.className = "name";
    name.textContent = app.name;
    button.append(icon, name);
    return button;
  };

  const draw = () => {
    const shown = matching(apps, filter.value);
    grid.replaceChildren(...shown.map(tile));
    empty.hidden = shown.length > 0;
    empty.textContent = loaded ? "No apps match." : "Loading apps…";
  };

  const launch = (id) => {
    const app = apps.find((candidate) => candidate.id === id);
    if (app) onLaunch(app);
  };

  filter.addEventListener("input", draw);
  filter.addEventListener("keydown", (event) => {
    if (event.key !== "Enter") return;
    filter.blur();
    launch(matching(apps, filter.value)[0]?.id);
  });
  // One listener for the grid; a click does not fire when the touch scrolled.
  grid.addEventListener("click", (event) => launch(event.target.closest("button")?.dataset.app));
  draw();

  return {
    // Asked each time the screen opens, so newly installed apps appear.
    refresh: () => send({ t: "apps" }),
    render(list) {
      apps = list;
      loaded = true;
      draw();
    },
  };
}
