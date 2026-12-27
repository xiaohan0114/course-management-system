const resetTokenField = document.querySelector("#reset-token");
if (resetTokenField && window.location.hash) {
    const fragment = new URLSearchParams(window.location.hash.slice(1));
    resetTokenField.value = fragment.get("token") || "";
    window.history.replaceState(null, "", window.location.pathname);
}
