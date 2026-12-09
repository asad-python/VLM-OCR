import './style.css'

document.querySelector('#app').innerHTML = `
  <header class="hero">
    <div class="hero__content">
      <h1>Receipt Review</h1>
      <p class="hero__intro">Check totals and duplicates against your receipt images.</p>
      <div class="privacy"><span aria-hidden="true"></span> Processing stays on this computer</div>
    </div>
  </header>

  <main>
    <section class="panel upload-panel" aria-labelledby="upload-title">
      <div class="panel__heading">
        <h2 id="upload-title">Add receipts</h2>
        <p>PNG or JPEG · up to 8 MB each</p>
      </div>
      <label class="drop-zone" for="files" id="drop-zone">
        <input id="files" type="file" accept="image/png,image/jpeg" multiple>
        <span class="drop-zone__icon" aria-hidden="true">+</span>
        <strong>Choose images</strong>
        <span>or drop them here</span>
      </label>
      <button id="upload" class="button" type="button">Read receipts</button>
      <p id="status" class="status" role="status" aria-live="polite"></p>
      <ul id="uploads" class="receipt-list" aria-label="Uploaded receipts"></ul>
    </section>

    <aside id="receipt-preview" class="panel receipt-preview" aria-labelledby="preview-title">
      <div class="panel__heading">
        <h2 id="preview-title" tabindex="-1">Receipt preview</h2>
        <a id="open-preview" class="preview-link" target="_blank" rel="noopener" hidden>Open full size</a>
      </div>
      <p id="preview-name" class="preview-name" aria-live="polite" hidden></p>
      <div class="preview-stage">
        <div id="preview-empty" class="preview-empty">
          <span class="preview-placeholder" aria-hidden="true"></span>
          <p>Upload a receipt to see it here.</p>
        </div>
        <img id="preview-image" alt="" hidden>
        <p id="preview-error" role="status" hidden>Could not load the receipt image.</p>
      </div>
    </aside>

    <form id="ask" class="panel" aria-labelledby="ask-title">
      <div class="panel__heading">
        <h2 id="ask-title">Ask a question</h2>
      </div>
      <label class="field-label" for="question">What would you like to review?</label>
      <textarea id="question" maxlength="500" required>Which receipts include a delivery fee?</textarea>
      <div class="suggestions" aria-label="Suggested questions">
        <button type="button" data-question="Which totals are inconsistent?">Check inconsistent totals</button>
        <button type="button" data-question="Find duplicates">Find duplicates</button>
        <button type="button" data-question="What is the printed final total?">Read final totals</button>
      </div>
      <label class="model-toggle">
        <input id="llm" type="checkbox">
        <span class="toggle" aria-hidden="true"></span>
        <span><strong>Explain with Gemma 4</strong><small>Runs through local Ollama</small></span>
      </label>
      <button class="button button--primary" type="submit">Review receipts</button>
    </form>

    <section id="result" class="panel results" hidden aria-live="polite" aria-labelledby="results-title">
      <div class="panel__heading"><h2 id="results-title">Results</h2></div>
      <p id="message" class="result-message"></p>
      <div id="synthesis" class="synthesis" hidden><p class="synthesis__label">Gemma 4 explanation</p><p id="synthesis-text"></p></div>
      <ul id="findings" class="findings"></ul>
      <div id="evidence" class="evidence" hidden><h3>Receipt evidence</h3><ul id="links"></ul></div>
    </section>
  </main>

  <footer>Receipt Review Assistant · OCR and AI results should be verified against the source image.</footer>
`

const el = (id) => document.getElementById(id)

async function request(path, options) {
  const response = await fetch(path, options)
  const contentType = response.headers.get('content-type') || ''
  const data = contentType.includes('application/json') ? await response.json() : null
  if (!response.ok) throw new Error(data?.error || `Request failed (${response.status})`)
  return data
}

function addListItem(listId, text, url, className = '') {
  const li = document.createElement('li')
  if (className) li.className = className
  const content = url ? document.createElement('a') : document.createElement('span')
  content.textContent = text
  if (url) {
    content.href = url
    content.target = '_blank'
    content.rel = 'noopener'
  }
  li.append(content)
  el(listId).append(li)
  return content
}

function showPreview({ name, url }, reveal = false) {
  const image = el('preview-image')
  const open = el('open-preview')
  const caption = el('preview-name')
  caption.textContent = name
  caption.hidden = false
  el('preview-empty').hidden = true
  el('preview-error').hidden = true
  image.alt = name
  image.src = url
  image.hidden = false
  open.href = url
  open.hidden = false

  const receiptPath = url.split('/')[2]
  for (const link of el('uploads').querySelectorAll('a')) {
    if (link.pathname.split('/')[2] === receiptPath) {
      link.setAttribute('aria-current', 'true')
    } else {
      link.removeAttribute('aria-current')
    }
  }
  if (reveal) {
    el('preview-title').focus({ preventScroll: true })
    el('receipt-preview').scrollIntoView({ block: 'nearest' })
  }
}

function previewOnClick(link, receipt, reveal = false) {
  link.addEventListener('click', (event) => {
    if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return
    event.preventDefault()
    showPreview(receipt, reveal)
  })
}

el('preview-image').addEventListener('error', () => {
  el('preview-image').hidden = true
  el('preview-error').hidden = false
})

async function uploadFiles(files) {
  if (el('upload').disabled) return
  if (!files.length) {
    el('status').textContent = 'Choose one or more receipt images first.'
    return
  }
  el('upload').disabled = true
  el('status').textContent = `Reading ${files.length} ${files.length === 1 ? 'image' : 'images'}…`
  let firstSuccess = true
  for (const file of files) {
    try {
      const result = await request('/upload', {
        method: 'POST',
        headers: { 'X-Receipt-Name': encodeURIComponent(file.name) },
        body: file,
      })
      const link = addListItem('uploads', `${result.name} · ${result.lines} OCR lines`, result.url)
      previewOnClick(link, result, true)
      if (firstSuccess) {
        showPreview(result)
        firstSuccess = false
      }
    } catch (error) {
      addListItem('uploads', `${file.name} · ${error.message}`, null, 'receipt-list__error')
    }
  }
  el('status').textContent = 'Upload processing complete.'
  el('files').value = ''
  el('upload').disabled = false
}

el('upload').addEventListener('click', () => uploadFiles(Array.from(el('files').files)))

const dropZone = el('drop-zone')
for (const eventName of ['dragenter', 'dragover']) {
  dropZone.addEventListener(eventName, (event) => {
    event.preventDefault()
    dropZone.classList.add('drop-zone--active')
  })
}
for (const eventName of ['dragleave', 'drop']) {
  dropZone.addEventListener(eventName, (event) => {
    event.preventDefault()
    dropZone.classList.remove('drop-zone--active')
  })
}
dropZone.addEventListener('drop', (event) => uploadFiles(Array.from(event.dataTransfer.files)))

document.querySelectorAll('[data-question]').forEach((button) => {
  button.addEventListener('click', () => {
    el('question').value = button.dataset.question
    el('question').focus()
  })
})

el('ask').addEventListener('submit', async (event) => {
  event.preventDefault()
  const button = el('ask').querySelector('[type="submit"]')
  button.disabled = true
  el('result').hidden = false
  el('message').textContent = 'Reviewing receipts…'
  el('synthesis').hidden = true
  el('synthesis-text').textContent = ''
  el('findings').replaceChildren()
  el('links').replaceChildren()
  el('evidence').hidden = true
  el('result').scrollIntoView({ behavior: 'smooth', block: 'start' })
  try {
    const result = await request('/ask', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ question: el('question').value, llm: el('llm').checked }),
    })
    el('message').textContent = result.message
    const synthesis = result.synthesis?.answer || result.synthesis_note || result.synthesis_error
    if (synthesis) {
      el('synthesis-text').textContent = synthesis
      el('synthesis').hidden = false
    }
    for (const finding of result.items) addListItem('findings', finding)
    for (const ref of result.refs) {
      const cited = result.synthesis?.sources.includes(ref.id) ? ' · cited by Gemma 4' : ''
      const candidate = ref.ocr_candidate ? ' · unverified OCR' : ''
      const link = addListItem('links', `${ref.name} · ${ref.text}${cited}${candidate}`, ref.url)
      if (ref.url) previewOnClick(link, { name: `${ref.name} · ${ref.text}`, url: ref.url }, true)
    }
    el('evidence').hidden = !result.refs.length
  } catch (error) {
    el('message').textContent = error.message
  } finally {
    button.disabled = false
  }
})
