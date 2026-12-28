const form = document.querySelector("#rule-form");
if (form) {
    const fields = Array.from(form.querySelectorAll("[data-current]"));
    const badge = document.querySelector("#validity");
    const dialog = form.querySelector("dialog");
    const publish = document.querySelector("#publish");

    function updateTotal() {
        let sum = 0;
        let valid = true;
        for (const field of fields) {
            const integer = /^[0-9]{1,3}$/.test(field.value) && Number(field.value) <= 100;
            field.setAttribute("aria-invalid", String(!integer));
            if (integer) sum += Number(field.value);
            else valid = false;
        }
        document.querySelector("#total").textContent = valid ? sum : "—";
        publish.disabled = !valid || sum !== 100;
        badge.textContent = !valid ? "請檢查欄位" : sum === 100 ? "可發布" : "合計須為 100";
        badge.classList.toggle("error", publish.disabled);
    }

    form.addEventListener("input", updateTotal);
    form.addEventListener("submit", event => {
        if (!dialog.open) {
            event.preventDefault();
            dialog.showModal();
        }
    });
    document.querySelector("#cancel").addEventListener("click", () => dialog.close());
    updateTotal();
}
