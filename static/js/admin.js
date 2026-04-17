document.addEventListener('DOMContentLoaded', () => {

  document.querySelectorAll('select[name="type"], select[name="user_id"]').forEach(sel => {
    sel.addEventListener('change', () => sel.closest('form').submit());
  });

  document.querySelectorAll('form[data-confirm]').forEach(form => {
    form.addEventListener('submit', e => {
      if (!confirm(form.dataset.confirm)) e.preventDefault();
    });
  });

  setTimeout(() => {
    document.querySelectorAll('.flash-container .alert').forEach(el => {
      const inst = bootstrap.Alert.getOrCreateInstance(el);
      inst.close();
    });
  }, 6000);

});
