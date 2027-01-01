(function () {
  document.querySelectorAll('.btn').forEach(function (button) {
    button.addEventListener('click', function () {
      if (button.disabled) return;
      button.setAttribute('data-pressed', 'true');
    });
  });
})();
