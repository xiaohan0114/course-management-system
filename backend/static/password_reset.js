(() => {
    const input = document.getElementById("recovery-token");
    if (!input) return;
    const token = location.hash.slice(1);
    if (!token && /^[A-Za-z0-9_-]{43}$/.test(input.value)) return;
    if (/^[A-Za-z0-9_-]{43}$/.test(token)) {
        input.value = token;
        history.replaceState(null, "", location.pathname);
    } else {
        document.getElementById("token-warning").hidden = false;
        input.form.querySelector("button[type=submit]").disabled = true;
    }
})();
