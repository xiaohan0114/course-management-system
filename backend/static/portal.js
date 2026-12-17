const programFilter = document.querySelector('.search-panel select[name="program"]');
const gradeFilter = document.querySelector('.search-panel select[name="grade"]');
if (programFilter && gradeFilter) {
    function syncGrades() {
        const twoYear = programFilter.value === "二技";
        for (const option of gradeFilter.querySelectorAll("[data-four-year-grade]")) {
            if (twoYear && option.selected) gradeFilter.value = "";
            option.hidden = twoYear;
            option.disabled = twoYear;
        }
    }
    syncGrades();
    programFilter.addEventListener("change", syncGrades);
}

const periodRange = document.querySelector(".period-range");
if (periodRange) {
    const times = JSON.parse(periodRange.dataset.periodTimes);
    const start = periodRange.querySelector("#period_from");
    const end = periodRange.querySelector("#period_to");

    periodRange.addEventListener("input", (event) => {
        if (start.valueAsNumber > end.valueAsNumber) {
            const other = event.target === start ? end : start;
            other.value = event.target.value;
        }

        for (const input of [start, end]) {
            const [from, to] = times[input.valueAsNumber - 1];
            const label = "第 " + input.value + " 節 " + from + "–" + to;
            periodRange.querySelector('output[for="' + input.id + '"]').value = label;
            input.setAttribute("aria-valuetext", label);
        }
    });
}

const resultsDialog = document.querySelector("#no-results-dialog");
if (resultsDialog) {
    resultsDialog.showModal();
    resultsDialog.addEventListener("close", () => document.querySelector("#keyword").focus());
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
