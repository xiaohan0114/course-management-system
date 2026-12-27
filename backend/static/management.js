const picker = document.querySelector(".period-picker details");

if (picker) {
    const toggle = picker.querySelector("summary");
    const summary = picker.querySelector("#period-value");

    picker.addEventListener("change", () => {
        const periods = Array.from(picker.querySelectorAll("input:checked"), input => input.value);
        summary.textContent = periods.length ? `第 ${periods.join("、")} 節` : "請選擇節次";
    });

    document.addEventListener("click", event => {
        if (!picker.contains(event.target)) picker.open = false;
    });
    picker.addEventListener("keydown", event => {
        if (event.key === "Escape" && picker.open) {
            picker.open = false;
            toggle.focus();
        }
    });
    picker.addEventListener("focusout", event => {
        if (event.relatedTarget && !picker.contains(event.relatedTarget)) picker.open = false;
    });
}
