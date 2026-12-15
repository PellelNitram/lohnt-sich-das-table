// GoatCounter events for clicks and interactions. Only included when GOATCOUNTER_URL is set.
// Must load after app.js: the handlers below read the state app.js has just updated.
(() => {
  const SEARCH_PAUSE_MS = 1500;
  const MAX_TERM_LENGTH = 40;

  function track(name) {
    // count.js loads asynchronously and may be blocked: then the event is simply dropped.
    if (window.goatcounter && window.goatcounter.count) {
      window.goatcounter.count({ path: name, title: name, event: true });
    }
  }

  // Every link and button carries data-track in the server-rendered page.
  function onClick(event) {
    if (event.type === "auxclick" && event.button !== 1) return; // only the middle button opens links
    const el = event.target.closest("[data-track]");
    if (el) {
      let name = el.dataset.track;
      if (el.id === "expand") name = el.getAttribute("aria-expanded") === "true" ? "table-expand" : "table-collapse";
      track(name);
      return;
    }
    const header = event.target.closest("th[data-key]");
    if (header && event.type === "click") track(`sort/${header.dataset.key}`);
  }
  document.addEventListener("click", onClick);
  document.addEventListener("auxclick", onClick);

  // Search is counted once typing pauses; the term is sent as well, cut to 40 characters.
  const search = document.getElementById("search");
  const noMatch = document.getElementById("no-match");
  if (search && noMatch) {
    let timer;
    search.addEventListener("input", () => {
      clearTimeout(timer);
      timer = setTimeout(() => {
        const term = search.value.toLowerCase().trim();
        if (!term) return;
        const shortTerm = term.slice(0, MAX_TERM_LENGTH);
        track(noMatch.hidden ? `search/${shortTerm}` : `search-no-result/${shortTerm}`);
      }, SEARCH_PAUSE_MS);
    });
  }

  const charts = document.getElementById("charts");
  if (charts && "IntersectionObserver" in window) {
    const observer = new IntersectionObserver(entries => {
      if (!entries.some(e => e.isIntersecting)) return;
      track("charts-seen");
      observer.disconnect();
    });
    observer.observe(charts);
  }
})();
