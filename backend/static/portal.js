const programFilter = document.querySelector('.search-panel select[name="program"]');
const dropdowns = document.querySelectorAll(".filter-dropdown");

function updateFilterSummary(dropdown) {
    const selected = [...dropdown.querySelectorAll("input:checked")];
    const value = dropdown.querySelector(".filter-value");
    if (dropdown.closest("#preferences")) {
        const labels = selected.map((input) => input.closest("label").textContent.trim());
        value.textContent = labels.join("、") || "全部";
        value.title = value.textContent;
    } else {
        value.textContent = selected.length ? selected.length + " 項" : "全部";
    }
}

for (const dropdown of dropdowns) {
    if (dropdown.closest("#preferences")) updateFilterSummary(dropdown);
    dropdown.addEventListener("change", () => updateFilterSummary(dropdown));
    dropdown.addEventListener("toggle", () => {
        if (!dropdown.open) return;
        for (const other of dropdowns) {
            if (other !== dropdown) other.open = false;
        }
    });
    dropdown.addEventListener("keydown", (event) => {
        if (event.key === "Escape" && dropdown.open) {
            dropdown.open = false;
            dropdown.querySelector("summary").focus();
        }
    });
}
document.addEventListener("click", (event) => {
    for (const dropdown of dropdowns) {
        if (!dropdown.contains(event.target)) dropdown.open = false;
    }
});

if (programFilter) {
    const seniorGrades = document.querySelectorAll("[data-four-year-grade]");
    const gradeDropdown = seniorGrades[0].closest(".filter-dropdown");
    const syncGrades = () => {
        const twoYear = programFilter.value === "二技";
        for (const option of seniorGrades) {
            const input = option.querySelector("input");
            option.hidden = twoYear;
            input.disabled = twoYear;
            if (twoYear) input.checked = false;
        }
        updateFilterSummary(gradeDropdown);
    };
    syncGrades();
    programFilter.addEventListener("change", syncGrades);
}

const periodRange = document.querySelector(".period-range");
if (periodRange) {
    const times = JSON.parse(periodRange.dataset.periodTimes);
    const start = periodRange.querySelector("#period_from");
    const end = periodRange.querySelector("#period_to");
    const track = periodRange.querySelector(".period-track");

    function updatePeriodRange() {
        for (const input of [start, end]) {
            const [from, to] = times[input.valueAsNumber - 1];
            const label = "第 " + input.value + " 節 " + from + "–" + to;
            const output = periodRange.querySelector('output[for="' + input.id + '"]');
            if (periodRange.classList.contains("rec-period")) {
                output.value = "第 " + input.value + " 節 · " + (input === start ? from : to);
            } else {
                output.value = (input === start ? "起始 " : "結束 ") + label;
            }
            input.setAttribute("aria-valuetext", label);
        }
        track.style.setProperty("--from", (start.valueAsNumber - 1) / (times.length - 1) * 100 + "%");
        track.style.setProperty("--to", (end.valueAsNumber - 1) / (times.length - 1) * 100 + "%");
        track.classList.toggle("same-period", start.value === end.value);
    }
    periodRange.addEventListener("input", (event) => {
        if (start.valueAsNumber > end.valueAsNumber) {
            event.target.value = event.target === start ? end.value : start.value;
        }
        updatePeriodRange();
    });
    updatePeriodRange();
}

const searchPanel = document.querySelector(".search-panel");
if (searchPanel) {
    const activeFilters = searchPanel.querySelector(".active-filters");
    const chips = activeFilters.querySelector(".filter-chips");
    const clearFilters = activeFilters.querySelector(".clear-filters");
    const keyword = searchPanel.querySelector("#keyword");
    const start = periodRange.querySelector("#period_from");
    const end = periodRange.querySelector("#period_to");
    const results = document.querySelector("#course-search-results");
    const feedback = searchPanel.querySelector(".search-feedback");
    let resultsRequest;

    async function refreshSearchResults(search = new URLSearchParams(new FormData(searchPanel))) {
        resultsRequest?.abort();
        const request = new AbortController();
        resultsRequest = request;
        const url = new URL(searchPanel.action);
        url.search = search;
        results.setAttribute("aria-busy", "true");
        feedback.hidden = true;
        try {
            const response = await fetch(url, {
                headers: { "X-Course-Results": "1" },
                signal: request.signal,
            });
            if (!response.ok) throw new Error("Search request failed");
            const html = await response.text();
            if (request.signal.aborted) return;
            results.innerHTML = html;
            window.history.replaceState(window.history.state, "", url);
            showResultsDialog();
        } catch {
            if (request.signal.aborted) return;
            feedback.textContent = "無法更新搜尋結果，請再按一次搜尋。";
            feedback.hidden = false;
        } finally {
            if (resultsRequest === request) results.removeAttribute("aria-busy");
        }
    }

    function addFilterChip(label, clear) {
        const item = document.createElement("li");
        const button = document.createElement("button");
        button.className = "filter-chip";
        button.type = "button";
        button.setAttribute("aria-label", "清除條件 " + label);
        button.textContent = label;
        const cross = document.createElement("span");
        cross.textContent = "×";
        cross.setAttribute("aria-hidden", "true");
        button.append(cross);
        button.addEventListener("click", () => {
            const focused = document.activeElement === button;
            const next = item.nextElementSibling || item.previousElementSibling;
            const nextLabel = next?.querySelector("button").getAttribute("aria-label");
            clear();
            showActiveFilters();
            if (focused) {
                const nextButton = [...chips.querySelectorAll("button")]
                    .find((candidate) => candidate.getAttribute("aria-label") === nextLabel);
                (nextButton || keyword).focus({ preventScroll: true });
            }
            refreshSearchResults();
        });
        item.append(button);
        chips.append(item);
    }

    function showActiveFilters() {
        chips.replaceChildren();
        if (keyword.value.trim()) {
            addFilterChip(keyword.value.trim(), () => { keyword.value = ""; });
        }
        for (const control of searchPanel.querySelectorAll("select, .filter-options input:checked:not(:disabled)")) {
            if (control === programFilter) {
                if (control.value) addFilterChip(control.selectedOptions[0].textContent.trim(), () => {
                    control.value = "";
                    control.dispatchEvent(new Event("change"));
                });
            } else {
                addFilterChip(control.closest("label").textContent.trim(), () => {
                    control.checked = false;
                    updateFilterSummary(control.closest(".filter-dropdown"));
                });
            }
        }
        if (start.value !== start.min || end.value !== end.max) {
            const periods = start.value === end.value ? start.value : start.value + "–" + end.value;
            addFilterChip("第 " + periods + " 節", () => {
                start.value = start.min;
                end.value = end.max;
                start.dispatchEvent(new Event("input"));
            });
        }
        activeFilters.hidden = !chips.childElementCount;
    }

    clearFilters.addEventListener("click", (event) => {
        if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
        event.preventDefault();
        const focused = document.activeElement === clearFilters;
        keyword.value = "";
        programFilter.value = "";
        for (const dropdown of dropdowns) {
            for (const input of dropdown.querySelectorAll("input:checked")) {
                input.checked = false;
            }
            updateFilterSummary(dropdown);
        }
        programFilter.dispatchEvent(new Event("change"));
        start.value = start.min;
        end.value = end.max;
        start.dispatchEvent(new Event("input"));
        showActiveFilters();
        if (focused) keyword.focus({ preventScroll: true });
        refreshSearchResults("");
    });

    searchPanel.addEventListener("input", showActiveFilters);
    searchPanel.addEventListener("change", showActiveFilters);
    showActiveFilters();
}

function showResultsDialog() {
    const resultsDialog = document.querySelector("#no-results-dialog");
    if (resultsDialog) {
        resultsDialog.showModal();
        resultsDialog.addEventListener("close", () => document.querySelector("#keyword").focus({ preventScroll: true }));
    }
}
showResultsDialog();

const courseDetailDialog = document.querySelector("#course-detail-dialog");
if (courseDetailDialog?.showModal) {
    const content = courseDetailDialog.querySelector(".course-detail-content");
    const status = courseDetailDialog.querySelector(".course-detail-status");
    const fallback = courseDetailDialog.querySelector(".course-detail-fallback");
    let detailRequest;
    let detailTrigger;

    courseDetailDialog.addEventListener("close", () => {
        detailRequest?.abort();
        detailTrigger?.focus({ preventScroll: true });
    });

    document.addEventListener("click", async (event) => {
        const link = event.target.closest("[data-course-detail]");
        if (!link || event.defaultPrevented || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
        event.preventDefault();
        detailTrigger = link;
        detailRequest?.abort();
        const request = new AbortController();
        detailRequest = request;
        content.replaceChildren();
        status.textContent = "正在載入課程詳細資訊…";
        status.hidden = false;
        fallback.href = link.href;
        fallback.hidden = true;
        if (!courseDetailDialog.open) courseDetailDialog.showModal();

        try {
            const response = await fetch(link.href, {
                headers: { "X-Course-Detail": "1" },
                signal: request.signal,
            });
            if (!response.ok) throw new Error("Course details unavailable");
            const html = await response.text();
            if (request.signal.aborted) return;
            content.innerHTML = html;
            status.hidden = true;
        } catch {
            if (request.signal.aborted) return;
            status.textContent = "無法載入課程詳細資訊。";
            fallback.hidden = false;
        }
    });
}

const loginErrorDialog = document.querySelector("#login-error-dialog");
if (loginErrorDialog?.showModal) {
    loginErrorDialog.addEventListener("close", () => document.querySelector("#student-number")?.focus());
    loginErrorDialog.showModal();
}

document.addEventListener("submit", async (event) => {
    const form = event.target;
    if (!form.matches(".favorite-form")) {
        return;
    }

    event.preventDefault();
    const button = form.querySelector(".favorite-heart");
    if (button.getAttribute("aria-disabled") === "true") {
        return;
    }

    const feedback = form.querySelector(".favorite-feedback");
    feedback.textContent = "";
    button.setAttribute("aria-disabled", "true");
    try {
        const body = new FormData(form);
        body.set("action", button.value);
        const response = await fetch(form.getAttribute("action"), {
            method: "POST",
            headers: { Accept: "application/json" },
            body,
        });
        const result = await response.json();
        if (!response.ok || typeof result.favorite !== "boolean") {
            feedback.textContent = result.message || "收藏狀態更新失敗，請再試一次。";
            return;
        }

        const emptyMessage = document.querySelector("#favorites-empty");
        if (emptyMessage && !result.favorite) {
            const row = form.closest("tr");
            const focusTarget = (row.nextElementSibling || row.previousElementSibling)
                ?.querySelector(".favorite-heart");
            const restoreFocus = document.activeElement === button;
            const results = form.closest(".course-results");
            row.remove();
            if (!results.querySelector(".favorite-heart")) {
                results.remove();
                emptyMessage.hidden = false;
            }
            if (restoreFocus) {
                (focusTarget || emptyMessage).focus({ preventScroll: true });
            }
            return;
        }

        button.setAttribute("aria-pressed", String(result.favorite));
        button.value = result.favorite ? "remove" : "add";
        button.title = result.favorite ? "取消收藏" : "加入收藏";
        button.querySelector("span").textContent = result.favorite ? "♥︎" : "♡";
    } catch {
        feedback.textContent = "收藏狀態更新失敗，請再試一次。";
    } finally {
        button.removeAttribute("aria-disabled");
    }
});


const recommendationFilter = document.querySelector('.rec-strict input[name="strict"]');
recommendationFilter?.addEventListener("change", () => {
    recommendationFilter.form.requestSubmit();
});
