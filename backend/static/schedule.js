const scheduleArea = document.querySelector("#planner") || document.querySelector("main");
const schedulePreview = document.querySelector("#planner-preview");
const plannerStatus = document.querySelector("#planner-status");
const slotDialog = document.querySelector("#slot-dialog");
const slotFilter = document.querySelector("#slot-filter");
const slotStatus = document.querySelector("#slot-status");
const slotCount = document.querySelector("#slot-count");
const slotCourses = document.querySelector("#slot-courses");
const conflictDialog = document.querySelector("#conflict-dialog");
const leaveScheduleDialog = document.querySelector("#schedule-leave-dialog");
const saveScheduleDialog = document.querySelector("#schedule-save-dialog");
const scheduleConfirmDialog = document.querySelector("#schedule-confirm-dialog");
let slotRequest;
let slotUrl;
let latestScheduledIds;
let pendingScheduleForm;

function confirmConflict(courseName, conflicts) {
    const message = courseName + "與以下課程衝堂。仍要加入預排嗎？";
    if (!conflictDialog?.showModal) {
        return window.confirm([message, ...conflicts].join("\n"));
    }
    conflictDialog.querySelector("#conflict-message").textContent = message;
    const items = conflicts.map((name) => {
        const item = document.createElement("li");
        item.textContent = name;
        return item;
    });
    conflictDialog.querySelector("#conflict-courses").replaceChildren(...items);
    conflictDialog.returnValue = "";
    return new Promise((resolve) => {
        conflictDialog.addEventListener("close", () => {
            resolve(conflictDialog.returnValue === "confirm");
        }, { once: true });
        conflictDialog.showModal();
    });
}

function syncScheduleButtons(root, scheduledIds) {
    for (const form of root.querySelectorAll(".schedule-form")) {
        const button = form.querySelector("button");
        const scheduled = scheduledIds.has(Number(form.dataset.courseId));
        const label = scheduled ? "移除預排" : "加入預排";
        button.value = scheduled ? "remove" : "add";
        button.textContent = label;
        button.setAttribute("aria-label", label + " " + form.dataset.courseName);
    }
}

function filterSlotCourses() {
    const keyword = slotFilter.value.trim().toLowerCase();
    const courses = slotCourses.querySelectorAll(".planner-candidates > li");
    let visible = 0;
    for (const course of courses) {
        const name = course.querySelector("strong").textContent.toLowerCase();
        course.hidden = !name.includes(keyword);
        if (!course.hidden) visible++;
    }
    if (!courses.length) {
        slotCount.textContent = "這個時段沒有課程。";
    } else {
        slotCount.textContent = keyword ? `顯示 ${visible}／${courses.length} 門課` : `共 ${courses.length} 門課`;
    }
}

slotFilter?.addEventListener("input", filterSlotCourses);
slotDialog?.addEventListener("close", () => {
    slotRequest?.abort();
    const trigger = [...schedulePreview.querySelectorAll(".slot-add")]
        .find((button) => button.dataset.slotUrl === slotUrl);
    trigger?.focus({ preventScroll: true });
});

scheduleConfirmDialog?.addEventListener("close", () => {
    const form = pendingScheduleForm;
    pendingScheduleForm = undefined;
    if (!form || scheduleConfirmDialog.returnValue !== "confirm") return;
    const confirmed = document.createElement("input");
    confirmed.type = "hidden";
    confirmed.name = "confirmed";
    confirmed.value = "yes";
    form.append(confirmed);
    form.submit();
});

leaveScheduleDialog?.addEventListener("close", () => {
    if (leaveScheduleDialog.returnValue === "save") saveScheduleDialog.showModal();
});

schedulePreview?.addEventListener("click", async (event) => {
    const back = event.target.closest("[data-return-records]");
    const save = event.target.closest("[data-open-schedule-save]");
    if (back || save) {
        if (scheduleArea.getAttribute("aria-busy") === "true") {
            event.preventDefault();
            return;
        }
        if (back?.hasAttribute("data-unsaved")) {
            event.preventDefault();
            leaveScheduleDialog.returnValue = "";
            leaveScheduleDialog.showModal();
        } else if (save) {
            saveScheduleDialog.showModal();
        }
        return;
    }
    const trigger = event.target.closest(".slot-add");
    if (!trigger) return;

    slotRequest?.abort();
    const request = new AbortController();
    slotRequest = request;
    slotUrl = trigger.dataset.slotUrl;
    slotDialog.querySelector("h2").textContent = trigger.dataset.slotLabel;
    slotFilter.value = "";
    slotFilter.disabled = true;
    slotStatus.classList.remove("error");
    slotStatus.textContent = "";
    slotCount.textContent = "載入中…";
    slotCourses.replaceChildren();
    slotDialog.showModal();
    try {
        const response = await fetch(slotUrl, {
            headers: { Accept: "application/json" },
            signal: request.signal,
        });
        const result = await response.json();
        if (request.signal.aborted || !slotDialog.open) return;
        if (!response.ok) {
            slotCount.textContent = result.message || "無法載入課程，請關閉後再試一次。";
            return;
        }
        slotCourses.innerHTML = result.courses;
        if (latestScheduledIds) syncScheduleButtons(slotCourses, latestScheduledIds);
        filterSlotCourses();
        slotFilter.disabled = false;
        slotFilter.focus();
    } catch {
        if (!request.signal.aborted) {
            slotCount.textContent = "無法載入課程，請關閉後再試一次。";
        }
    }
});

scheduleArea.addEventListener("submit", async (event) => {
    const form = event.target;
    if (form.matches("[data-confirm-title]")) {
        event.preventDefault();
        if (scheduleArea.getAttribute("aria-busy") === "true" || scheduleConfirmDialog.open) return;
        pendingScheduleForm = form;
        scheduleConfirmDialog.returnValue = "";
        scheduleConfirmDialog.querySelector("#schedule-confirm-title").textContent = form.dataset.confirmTitle;
        scheduleConfirmDialog.querySelector("#schedule-confirm-message").textContent = form.dataset.confirmMessage;
        scheduleConfirmDialog.querySelector("#schedule-confirm-action").textContent = form.dataset.confirmAction;
        scheduleConfirmDialog.showModal();
        return;
    }
    if (!form.matches(".schedule-form")) return;

    event.preventDefault();
    const feedback = form.querySelector(".schedule-feedback");
    if (scheduleArea.getAttribute("aria-busy") === "true") {
        if (feedback) feedback.textContent = "上一門課仍在處理中，請稍後再點一次。";
        return;
    }

    const button = form.querySelector("button");
    const action = button.value;
    const fromPreview = schedulePreview?.contains(form);
    const status = feedback || (slotDialog?.contains(form) ? slotStatus : plannerStatus);
    scheduleArea.setAttribute("aria-busy", "true");
    button.setAttribute("aria-disabled", "true");
    status.classList.remove("error");
    status.textContent = "";

    try {
        const body = new FormData(form);
        body.set("action", action);
        const update = async () => {
            const response = await fetch(form.getAttribute("action"), {
                method: "POST",
                headers: { Accept: "application/json" },
                body,
            });
            return [response, await response.json()];
        };
        let [response, result] = await update();
        while (response.status === 409 && result.confirmation) {
            if (!await confirmConflict(form.dataset.courseName, result.conflicts)) {
                if (feedback) feedback.textContent = "已取消，這門課未加入預排。";
                return;
            }
            body.set("confirm_conflict", result.confirmation);
            [response, result] = await update();
        }
        if (!response.ok) {
            status.textContent = result.message || "課表更新失敗，請再試一次。";
            status.classList.add("error");
            return;
        }

        if (form.closest(".rec-list")) {
            window.location.replace(form.dataset.resultsUrl);
            return;
        }
        if (schedulePreview) schedulePreview.innerHTML = result.preview;
        latestScheduledIds = new Set(result.scheduled_ids);
        syncScheduleButtons(slotCourses ?? scheduleArea, latestScheduledIds);
        if (fromPreview) {
            schedulePreview.querySelector("#planner-preview-title").focus({ preventScroll: true });
        }
        if (action === "add") status.textContent = form.dataset.courseName + "已加入預排。";
    } catch {
        status.textContent = "課表更新失敗，請再試一次。";
        status.classList.add("error");
    } finally {
        scheduleArea.removeAttribute("aria-busy");
        button.removeAttribute("aria-disabled");
    }
});
