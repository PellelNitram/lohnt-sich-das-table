// Progressive enhancement: the table is fully server-rendered (all rows visible without JS).
// This adds sorting, search, the collapsed view and the popup windows (agent prompt, method, impressum, privacy).
(() => {
  const COLLAPSED_ROWS = 6;
  const expand = document.getElementById("expand");
  const noMatch = document.getElementById("no-match");
  const table = document.getElementById("tbl");
  const search = document.getElementById("search");
  if (!table || !search || !expand) return;
  let expanded = false;

  const tbody = table.tBodies[0];
  const rows = Array.from(tbody.querySelectorAll("tr[data-profession]"));
  const headers = Array.from(table.tHead.querySelectorAll("th[data-key]"));
  let sortKey = "net";
  let sortDir = -1;

  function compare(a, b) {
    if (sortKey === "profession") {
      return sortDir * a.dataset.profession.localeCompare(b.dataset.profession, "de");
    }
    const va = a.dataset[sortKey], vb = b.dataset[sortKey];
    if (va === "" && vb === "") return 0;
    if (va === "") return 1; // empty values always last
    if (vb === "") return -1;
    if (sortKey === "date") return sortDir * va.localeCompare(vb);
    return sortDir * (parseFloat(va) - parseFloat(vb));
  }

  function render() {
    const q = search.value.toLowerCase().trim();
    let matches = 0;
    rows.sort(compare).forEach(tr => {
      const match = tr.dataset.profession.includes(q);
      if (match) matches += 1;
      // A search always shows every hit; the limit only applies to the unfiltered list.
      tr.hidden = !match || (q === "" && !expanded && matches > COLLAPSED_ROWS);
      tbody.appendChild(tr);
    });
    expand.hidden = q !== "" || rows.length <= COLLAPSED_ROWS;
    expand.textContent = expanded ? "Weniger anzeigen" : "Alle Einträge anzeigen";
    expand.setAttribute("aria-expanded", String(expanded));
    noMatch.hidden = !(q !== "" && matches === 0);
    headers.forEach(th => {
      const on = th.dataset.key === sortKey;
      th.classList.toggle("sorted", on);
      th.querySelector(".arrow").textContent = on ? (sortDir === -1 ? "▼" : "▲") : "";
    });
  }

  headers.forEach(th => th.addEventListener("click", () => {
    const key = th.dataset.key;
    if (key === sortKey) sortDir *= -1;
    else { sortKey = key; sortDir = key === "profession" ? 1 : -1; }
    render();
  }));
  search.addEventListener("input", render);
  expand.addEventListener("click", () => {
    expanded = !expanded;
    render();
    if (!expanded) document.getElementById("tabelle").scrollIntoView();
  });
  render();
})();

(() => {
  const dialog = document.getElementById("prompt-dialog");
  const open = document.querySelector("[data-open-prompt]");
  if (!dialog || !open) return;
  const prompt = document.getElementById("agent-prompt");
  const copy = dialog.querySelector("[data-copy-prompt]");
  const status = document.getElementById("copy-status");

  open.addEventListener("click", () => {
    status.textContent = "";
    dialog.showModal(); // Esc closes it and focus returns to the button
    prompt.scrollTop = 0;
  });
  copy.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(prompt.textContent);
      status.textContent = "Kopiert ✓";
    } catch {
      // Clipboard blocked: select the text so it can be copied by hand.
      window.getSelection().selectAllChildren(prompt);
      status.textContent = "Bitte den markierten Text kopieren.";
    }
  });
})();

(() => {
  // Footer buttons open the popup named in data-open.
  document.querySelectorAll("[data-open]").forEach(button => {
    const target = document.getElementById(button.dataset.open);
    if (target) button.addEventListener("click", () => target.showModal());
  });

  // Every popup closes via its button, Esc (built in) or a click on the backdrop.
  document.querySelectorAll("dialog").forEach(dialog => {
    dialog.querySelectorAll("[data-close]").forEach(b => b.addEventListener("click", () => dialog.close()));
    dialog.addEventListener("click", event => {
      if (event.target === dialog) dialog.close();
    });
  });
})();
