document.addEventListener('DOMContentLoaded', () => {

  const dropZone = document.getElementById('dropZone');
  const fileInput = document.getElementById('fileInput');
  const uploadBtn = document.getElementById('uploadBtn');
  const clearBtn = document.getElementById('clearFileBtn');
  const dropLabel = document.getElementById('dropLabel');
  const filePreview = document.getElementById('filePreview');
  const fileNameEl = document.getElementById('fileName');
  const fileSizeEl = document.getElementById('fileSize');

  if (!dropZone) return;

  ['dragenter', 'dragover'].forEach(evt => {
    dropZone.addEventListener(evt, e => {
      e.preventDefault();
      dropZone.classList.add('drag-over');
    });
  });
  ['dragleave', 'drop'].forEach(evt => {
    dropZone.addEventListener(evt, () => dropZone.classList.remove('drag-over'));
  });

  dropZone.addEventListener('drop', e => {
    e.preventDefault();
    const dt = e.dataTransfer;
    if (dt && dt.files.length) {
      const dataTransfer = new DataTransfer();
      dataTransfer.items.add(dt.files[0]);
      fileInput.files = dataTransfer.files;
      handleFileSelected(dt.files[0]);
    }
  });

  fileInput.addEventListener('change', () => {
    if (fileInput.files.length) handleFileSelected(fileInput.files[0]);
  });

  function handleFileSelected(file) {
    const maxBytes = 16 * 1024 * 1024;
    if (file.size > maxBytes) {
      showToast('File exceeds the 16 MB limit.', 'danger');
      resetDropZone();
      return;
    }

    dropLabel.classList.add('d-none');
    filePreview.classList.remove('d-none');
    fileNameEl.textContent = file.name;
    fileSizeEl.textContent = formatBytes(file.size);
    uploadBtn.disabled = false;
    clearBtn.classList.remove('d-none');
  }

  if (clearBtn) {
    clearBtn.addEventListener('click', resetDropZone);
  }

  function resetDropZone() {
    fileInput.value = '';
    dropLabel.classList.remove('d-none');
    filePreview.classList.add('d-none');
    uploadBtn.disabled = true;
    clearBtn.classList.add('d-none');
  }

  setTimeout(() => {
    document.querySelectorAll('.flash-container .alert').forEach(el => {
      const bsAlert = bootstrap.Alert.getOrCreateInstance(el);
      bsAlert.close();
    });
  }, 5000);

});


function formatBytes(bytes) {
  if (bytes === 0) return '0 B';
  const k = 1024;
  const units = ['B', 'KB', 'MB', 'GB'];
  const i = Math.floor(Math.log(bytes) / Math.log(k));
  return `${parseFloat((bytes / Math.pow(k, i)).toFixed(1))} ${units[i]}`;
}

function showToast(message, type = 'info') {
  const container = document.querySelector('.flash-container') || createFlashContainer();
  const div = document.createElement('div');
  div.className = `alert alert-${type} alert-dismissible fade show`;
  div.innerHTML = `${message}<button type="button" class="btn-close" data-bs-dismiss="alert"></button>`;
  container.prepend(div);
  setTimeout(() => bootstrap.Alert.getOrCreateInstance(div).close(), 5000);
}

function createFlashContainer() {
  const c = document.createElement('div');
  c.className = 'flash-container mb-4';
  document.querySelector('main .container').prepend(c);
  return c;
}
