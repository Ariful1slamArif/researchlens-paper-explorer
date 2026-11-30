const READER_KEY = "researchlens-reader-id";
const PAGE_SIZE = 8;
const CATEGORY_FOR_ARXIV = {
  "Machine Learning": "cs.LG",
  "Natural Language Processing": "cs.CL",
  "Computer Vision": "cs.CV"
};

const elements = {
  searchForm: document.querySelector("#search-form"),
  searchInput: document.querySelector("#search-input"),
  category: document.querySelector("#category-filter"),
  year: document.querySelector("#year-filter"),
  sort: document.querySelector("#sort-filter"),
  grid: document.querySelector("#paper-grid"),
  empty: document.querySelector("#empty-state"),
  emptyTitle: document.querySelector("#empty-title"),
  emptyCopy: document.querySelector("#empty-copy"),
  emptyAction: document.querySelector("#empty-action"),
  loading: document.querySelector("#loading-state"),
  total: document.querySelector("#result-total"),
  notice: document.querySelector("#result-notice"),
  pagination: document.querySelector("#pagination"),
  pageLabel: document.querySelector("#page-label"),
  previous: document.querySelector("#previous-page"),
  next: document.querySelector("#next-page"),
  libraryCount: document.querySelector("#library-count"),
  dialog: document.querySelector("#paper-dialog"),
  detail: document.querySelector("#paper-detail"),
  toasts: document.querySelector("#toast-region")
};

let readerId = createReaderId();
let activeSource = "demo";
let activeView = "discover";
let page = 1;
let totalPages = 1;
let currentItems = [];
let libraryItems = [];
let selectedPaper = null;

function createReaderId() {
  try {
    const saved = localStorage.getItem(READER_KEY);
    if (saved && /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i.test(saved)) {
      return saved;
    }
    const id = crypto.randomUUID();
    localStorage.setItem(READER_KEY, id);
    return id;
  } catch (error) {
    const id = crypto.randomUUID();
    const notice = document.querySelector("#storage-notice");
    notice.textContent = "Browser storage is unavailable. Your reading list identity will reset when this page closes.";
    console.warn("ResearchLens could not persist the browser reading-list ID.", error);
    return id;
  }
}

async function request(path, options = {}) {
  const headers = new Headers(options.headers || {});
  headers.set("X-Reader-ID", readerId);
  if (options.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  const response = await fetch(path, { ...options, headers });
  if (!response.ok) {
    let message = `Request failed (${response.status}).`;
    try {
      const body = await response.json();
      if (typeof body.detail === "string") message = body.detail;
    } catch (error) {
      console.warn("ResearchLens received a non-JSON API error.", error);
    }
    throw new Error(message);
  }
  if (response.status === 204) return null;
  return response.json();
}

function notify(message, isError = false) {
  const toast = document.createElement("div");
  toast.className = `toast${isError ? " is-error" : ""}`;
  toast.textContent = message;
  elements.toasts.append(toast);
  window.setTimeout(() => toast.remove(), 3600);
}

function formatDate(value) {
  const date = new Date(`${value}T00:00:00`);
  if (Number.isNaN(date.valueOf())) return value || "Date unavailable";
  return new Intl.DateTimeFormat(undefined, { year: "numeric", month: "short", day: "numeric" }).format(date);
}

function authorLine(authors) {
  if (!authors?.length) return "Author details unavailable";
  const first = authors.slice(0, 3).join(", ");
  return authors.length > 3 ? `${first} + ${authors.length - 3} more` : first;
}

function buildSavePayload(paper) {
  return {
    id: paper.id,
    title: paper.title,
    authors: paper.authors,
    abstract: paper.abstract,
    published: paper.published,
    category: paper.category,
    source: paper.source,
    source_url: paper.source_url,
    pdf_url: paper.pdf_url || null
  };
}

function isSaved(paper) {
  return libraryItems.some((item) => item.id === paper.id);
}

function makeCard(paper) {
  const card = document.createElement("article");
  card.className = "paper-card";

  const top = document.createElement("div");
  top.className = "card-topline";
  const category = document.createElement("span");
  category.className = "category-label";
  category.textContent = paper.category || "Research";
  const source = document.createElement("span");
  source.className = paper.source === "sample" ? "sample-label" : "arxiv-label";
  source.textContent = paper.source === "sample" ? "SAMPLE" : "ARXIV";
  top.append(category, source);

  const title = document.createElement("h3");
  title.className = "paper-title";
  title.textContent = paper.title;
  const authors = document.createElement("p");
  authors.className = "paper-authors";
  authors.textContent = authorLine(paper.authors);
  const abstract = document.createElement("p");
  abstract.className = "paper-abstract";
  abstract.textContent = paper.abstract;

  const bottom = document.createElement("div");
  bottom.className = "card-bottom";
  const date = document.createElement("time");
  date.className = "paper-date";
  date.dateTime = paper.published;
  date.textContent = formatDate(paper.published);
  const actions = document.createElement("div");
  actions.className = "card-actions";
  const read = document.createElement("button");
  read.className = "read-button";
  read.type = "button";
  read.textContent = "Read brief";
  read.addEventListener("click", () => openPaper(paper));
  const save = document.createElement("button");
  save.className = `save-button${isSaved(paper) ? " is-saved" : ""}`;
  save.type = "button";
  save.textContent = isSaved(paper) ? (activeView === "library" ? "Remove" : "Saved ✓") : "+ Save";
  save.setAttribute("aria-label", `${isSaved(paper) ? "Remove" : "Save"} ${paper.title}`);
  save.addEventListener("click", () => toggleSaved(paper));
  actions.append(read, save);
  bottom.append(date, actions);
  card.append(top, title, authors, abstract, bottom);
  title.addEventListener("click", () => openPaper(paper));
  title.tabIndex = 0;
  title.setAttribute("role", "button");
  title.setAttribute("aria-label", `Read brief: ${paper.title}`);
  title.addEventListener("keydown", (event) => {
    if (event.key === "Enter" || event.key === " ") {
      event.preventDefault();
      openPaper(paper);
    }
  });
  return card;
}

function renderPapers(papers) {
  elements.grid.replaceChildren();
  for (const paper of papers) elements.grid.append(makeCard(paper));
  elements.empty.hidden = papers.length > 0;
  elements.grid.hidden = papers.length === 0;
}

function setLoading(loading) {
  elements.loading.hidden = !loading;
  if (loading) {
    elements.grid.hidden = true;
    elements.empty.hidden = true;
    elements.pagination.hidden = true;
  }
}

function queryString() {
  const params = new URLSearchParams({
    source: activeSource,
    page: String(page),
    page_size: String(PAGE_SIZE),
    sort: elements.sort.value
  });
  const query = elements.searchInput.value.trim();
  if (query) params.set("q", query);
  let category = elements.category.value;
  if (activeSource === "arxiv" && CATEGORY_FOR_ARXIV[category]) {
    category = CATEGORY_FOR_ARXIV[category];
  }
  if (category) params.set("category", category);
  if (elements.year.value) params.set("year_from", elements.year.value);
  return params.toString();
}

async function loadLibrary() {
  const response = await request("/api/library");
  libraryItems = response.items;
  elements.libraryCount.textContent = String(response.total);
}

async function loadPapers() {
  if (activeView === "library") {
    try {
      setLoading(true);
      const response = await request("/api/library");
      libraryItems = response.items;
      elements.libraryCount.textContent = String(response.total);
      currentItems = response.items;
      elements.total.textContent = String(response.total);
      elements.notice.textContent = "Saved for this browser. The anonymous browser ID is not account authentication.";
      elements.pagination.hidden = true;
      renderPapers(response.items);
      if (response.items.length === 0) {
        elements.emptyTitle.textContent = "Your reading list is a blank page.";
        elements.emptyCopy.textContent = "Save a paper from Discover to keep it close.";
        elements.emptyAction.textContent = "Find a paper";
      }
    } catch (error) {
      showError(error);
    } finally {
      setLoading(false);
    }
    return;
  }

  try {
    setLoading(true);
    const response = await request(`/api/papers?${queryString()}`);
    currentItems = response.items;
    totalPages = Math.max(1, Math.ceil(response.total / response.page_size));
    elements.total.textContent = String(response.total);
    elements.notice.textContent = response.notice;
    renderPapers(response.items);
    elements.pagination.hidden = response.total <= response.page_size;
    elements.pageLabel.textContent = `Page ${response.page} of ${totalPages}`;
    elements.previous.disabled = page <= 1;
    elements.next.disabled = page >= totalPages;
    if (response.items.length === 0) {
      elements.emptyTitle.textContent = "No papers found";
      elements.emptyCopy.textContent = "Try another search or broaden your filters.";
      elements.emptyAction.textContent = "Explore sample papers";
    }
  } catch (error) {
    showError(error);
  } finally {
    setLoading(false);
  }
}

function showError(error) {
  console.error("ResearchLens request failed.", error);
  elements.grid.replaceChildren();
  elements.grid.hidden = true;
  elements.empty.hidden = false;
  elements.emptyTitle.textContent = "We couldn't load papers";
  elements.emptyCopy.textContent = error.message || "Please check your connection and try again.";
  elements.emptyAction.textContent = "Try again";
  elements.notice.textContent = "";
  elements.pagination.hidden = true;
}

async function toggleSaved(paper) {
  try {
    if (isSaved(paper)) {
      const params = new URLSearchParams({ paper_id: paper.id });
      await request(`/api/library?${params}`, { method: "DELETE" });
      libraryItems = libraryItems.filter((item) => item.id !== paper.id);
      notify("Removed from your reading list.");
    } else {
      await request("/api/library", {
        method: "PUT",
        body: JSON.stringify(buildSavePayload(paper))
      });
      libraryItems = [paper, ...libraryItems];
      notify("Saved to your reading list.");
    }
    elements.libraryCount.textContent = String(libraryItems.length);
    if (activeView === "library") {
      await loadPapers();
    } else {
      renderPapers(currentItems);
    }
    if (selectedPaper?.id === paper.id && elements.dialog.open) {
      renderPaperDetail(selectedPaper);
    }
  } catch (error) {
    notify(error.message || "Could not update your reading list.", true);
  }
}

function textElement(tag, className, value) {
  const element = document.createElement(tag);
  if (className) element.className = className;
  element.textContent = value;
  return element;
}

async function openPaper(paper) {
  selectedPaper = paper;
  renderPaperDetail(paper);
  elements.dialog.showModal();
  const relatedSection = elements.detail.querySelector("#related-papers");
  relatedSection.replaceChildren(textElement("p", "related-empty", "Looking for shared themes…"));
  try {
    const related = await request("/api/papers/related", {
      method: "POST",
      body: JSON.stringify(buildSavePayload(paper))
    });
    if (selectedPaper?.id === paper.id && elements.dialog.open) {
      renderRelated(related);
    }
  } catch (error) {
    if (selectedPaper?.id === paper.id) {
      relatedSection.replaceChildren(textElement("p", "related-empty", error.message));
    }
  }
}

function renderRelated(papers) {
  const relatedSection = elements.detail.querySelector("#related-papers");
  relatedSection.replaceChildren();
  if (!papers.length) {
    relatedSection.append(textElement("p", "related-empty", "No close matches in the current local collection yet."));
    return;
  }
  for (const paper of papers) {
    const item = document.createElement("button");
    item.type = "button";
    item.className = "related-item";
    item.append(
      textElement("strong", "", paper.title),
      textElement("span", "", `${paper.category} · ${formatDate(paper.published)}`)
    );
    item.addEventListener("click", () => openPaper(paper));
    relatedSection.append(item);
  }
}

function renderPaperDetail(paper) {
  const content = document.createElement("div");
  content.append(
    textElement("p", "detail-category", `${paper.category} · ${paper.source === "sample" ? "SAMPLE RECORD" : "ARXIV METADATA"}`),
    textElement("h2", "detail-title", paper.title),
    textElement("p", "detail-meta", `${authorLine(paper.authors)}\nPublished ${formatDate(paper.published)}`)
  );

  const analysis = document.createElement("span");
  analysis.className = "analysis-note";
  analysis.textContent = paper.analysis_label || "Demo heuristics · not AI";
  const summarySection = document.createElement("section");
  summarySection.className = "detail-section";
  summarySection.append(textElement("h3", "", "Brief summary"), analysis);
  summarySection.append(textElement("p", "detail-summary", paper.summary));
  content.append(summarySection);

  const keywordSection = document.createElement("section");
  keywordSection.className = "detail-section";
  keywordSection.append(textElement("h3", "", "Keyword signals"));
  const keywords = document.createElement("div");
  keywords.className = "keyword-list";
  for (const keyword of paper.keywords || []) keywords.append(textElement("span", "keyword-chip", keyword));
  keywordSection.append(keywords);
  content.append(keywordSection);

  const abstractSection = document.createElement("section");
  abstractSection.className = "detail-section";
  abstractSection.append(textElement("h3", "", "Abstract"));
  abstractSection.append(textElement("p", "detail-abstract", paper.abstract));
  content.append(abstractSection);

  const relatedSection = document.createElement("section");
  relatedSection.className = "detail-section";
  relatedSection.append(textElement("h3", "", "Related reading"));
  const relatedItems = document.createElement("div");
  relatedItems.id = "related-papers";
  relatedItems.className = "related-list";
  relatedSection.append(relatedItems);
  content.append(relatedSection);

  const actions = document.createElement("div");
  actions.className = "detail-actions";
  const sourceLink = document.createElement("a");
  sourceLink.href = paper.source_url;
  sourceLink.target = "_blank";
  sourceLink.rel = "noopener noreferrer";
  sourceLink.textContent = paper.source === "sample" ? "Sample source ↗" : "Open on arXiv ↗";
  actions.append(sourceLink);
  if (paper.pdf_url) {
    const pdfLink = document.createElement("a");
    pdfLink.href = paper.pdf_url;
    pdfLink.target = "_blank";
    pdfLink.rel = "noopener noreferrer";
    pdfLink.textContent = "View PDF ↗";
    actions.append(pdfLink);
  }
  const saveButton = document.createElement("button");
  saveButton.type = "button";
  saveButton.className = "detail-save";
  saveButton.textContent = isSaved(paper) ? "Remove from list" : "Save to reading list";
  saveButton.addEventListener("click", () => toggleSaved(paper));
  actions.append(saveButton);
  content.append(actions);
  elements.detail.replaceChildren(content);
}

function setView(view) {
  activeView = view;
  document.querySelectorAll(".nav-item").forEach((button) => {
    button.classList.toggle("is-active", button.dataset.view === view);
  });
  const isLibrary = view === "library";
  document.querySelector("#breadcrumb-current").textContent = isLibrary ? "Reading list" : "Discover";
  document.querySelector("#page-title").textContent = isLibrary ? "Keep the good ideas." : "Explore the frontier.";
  document.querySelector("#page-subtitle").textContent = isLibrary
    ? "Papers you have saved for a closer read."
    : "A calmer way to find the ideas shaping tomorrow.";
  document.querySelector("#results-title").firstChild.textContent = isLibrary ? "Your reading list " : "Latest discoveries ";
  document.querySelector("#search-form").hidden = isLibrary;
  document.querySelector(".search-tools").hidden = isLibrary;
  document.querySelector("#clear-filters").hidden = isLibrary;
  document.querySelector(".source-banner").hidden = isLibrary;
  page = 1;
  loadPapers();
}

document.querySelectorAll(".nav-item").forEach((button) => {
  button.addEventListener("click", () => setView(button.dataset.view));
});

document.querySelectorAll(".source-option").forEach((button) => {
  button.addEventListener("click", () => {
    activeSource = button.dataset.source;
    document.querySelectorAll(".source-option").forEach((option) => {
      const selected = option === button;
      option.classList.toggle("is-selected", selected);
      option.setAttribute("aria-pressed", String(selected));
    });
    page = 1;
    if (activeSource === "arxiv") {
      document.querySelector("#results-title").firstChild.textContent = "arXiv discoveries ";
    } else {
      document.querySelector("#results-title").firstChild.textContent = "Latest discoveries ";
    }
    loadPapers();
  });
});

document.querySelectorAll(".topic-link").forEach((button) => {
  button.addEventListener("click", () => {
    setView("discover");
    elements.category.value = button.dataset.category;
    page = 1;
    loadPapers();
  });
});

elements.searchForm.addEventListener("submit", (event) => {
  event.preventDefault();
  if (activeView !== "discover") setView("discover");
  page = 1;
  loadPapers();
});
elements.category.addEventListener("change", () => { page = 1; loadPapers(); });
elements.year.addEventListener("change", () => { page = 1; loadPapers(); });
elements.sort.addEventListener("change", () => { page = 1; loadPapers(); });
elements.previous.addEventListener("click", () => { if (page > 1) { page -= 1; loadPapers(); } });
elements.next.addEventListener("click", () => { if (page < totalPages) { page += 1; loadPapers(); } });

document.querySelector("#clear-filters").addEventListener("click", () => {
  elements.searchInput.value = "";
  elements.category.value = "";
  elements.year.value = "";
  elements.sort.value = "relevance";
  if (activeSource !== "demo") document.querySelector('[data-source="demo"]').click();
  else { page = 1; loadPapers(); }
});

elements.emptyAction.addEventListener("click", () => {
  if (activeView === "library") {
    setView("discover");
  } else if (elements.emptyTitle.textContent === "We couldn't load papers") {
    loadPapers();
  } else {
    document.querySelector("#clear-filters").click();
  }
});

document.querySelector("#dialog-close").addEventListener("click", () => elements.dialog.close());
elements.dialog.addEventListener("click", (event) => {
  if (event.target === elements.dialog) elements.dialog.close();
});
document.querySelector(".banner-dismiss").addEventListener("click", () => {
  document.querySelector(".source-banner").hidden = true;
});

loadLibrary()
  .catch((error) => {
    console.error("ResearchLens could not load the reading list.", error);
    notify("Reading list could not be loaded. You can still explore papers.", true);
  })
  .finally(loadPapers);
