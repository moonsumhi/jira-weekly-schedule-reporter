const test = require('node:test')
const assert = require('node:assert/strict')
const { readFileSync } = require('node:fs')
const path = require('node:path')
const vm = require('node:vm')
const ts = require('typescript')

function load(file, imports) {
  const source = readFileSync(path.join(__dirname, '../src', file), 'utf8')
  const { outputText } = ts.transpileModule(source, { compilerOptions: {
    module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022,
  } })
  const exports = {}
  vm.runInNewContext(outputText, {
    require: name => imports[name], exports, FormData, File, Blob, atob, setTimeout,
  })
  return exports
}

function fixture(post) {
  const warnings = []
  const shared = load('composables/useEditorImageUploads.ts', { 'boot/axios': { api: { post } } })
  const plan = load('pages/sr/components/deploymentPlanImages.ts', {
    vue: require('vue'),
    quasar: { useQuasar: () => ({ notify: n => warnings.push(n.message) }) },
    'src/composables/useEditorImageUploads': shared,
  })
  return { ...plan, ...plan.usePlanImages(), ...shared, warnings }
}

const url = n => '/api/uploads/pm/' + String(n).padStart(32, '0') + '.png'

test('이미지 너비는 각 삽입 위치에 저장하고 허용된 첨부 경로와 범위만 사용한다', () => {
  const { isPlanImage, planImageWidth, sizedPlanImage, resizeInlineImage } = fixture()
  const full = url(1)
  const half = full + '#width=50'
  assert.equal(isPlanImage(half), true)
  assert.equal(planImageWidth(half), 50)
  assert.equal(planImageWidth(full), null)
  assert.equal(sizedPlanImage(half, 75), full + '#width=75')
  assert.equal(sizedPlanImage(half, null), full)
  const sample = '![가](' + full + ') **확인** ![나](' + full + ')'
  assert.equal(resizeInlineImage(sample, full, 1, 50), '![가](' + full + ') **확인** ![나](' + half + ')')
  assert.equal(resizeInlineImage(sample, full, 1, 'remove'), '![가](' + full + ') **확인** ')
  assert.equal(resizeInlineImage('전 ![사진](<' + full + '>) 후', full, 0, 'remove'), '전  후')
  for (const suffix of ['#width=0', '#width=105', '#width=-10', '#width=50px', '?width=50', '#width=50#x']) {
    assert.equal(isPlanImage(full + suffix), false)
  }
})

test('작업결과서 사진을 복원할 때 빈 배열을 보내고 원상복구하면 변경 표시를 지운다', () => {
  const { imageChanges, toggleLinkedImage } = fixture()
  const before = { key: 'before1', linkedImages: [url(1), url(2)], savedExcluded: [url(1)] }
  const after = { ...before, key: 'after1', savedExcluded: [] }
  toggleLinkedImage(before, url(1))
  assert.deepEqual([...imageChanges.value.before1], [])
  toggleLinkedImage(after, url(1))
  toggleLinkedImage(before, url(2))
  toggleLinkedImage(before, url(1))
  assert.deepEqual([...imageChanges.value.before1], [url(1), url(2)])
  assert.deepEqual([...imageChanges.value.after1], [url(1)])
  toggleLinkedImage(before, url(2))
  toggleLinkedImage(after, url(1))
  assert.deepEqual(Object.keys(imageChanges.value), [])
  assert.deepEqual(before.savedExcluded, [url(1)])
})

test('세부사항에 붙여넣은 이미지를 순서대로 올리고 파일 주소만 삽입한다', async () => {
  const sent = [], inserted = []
  const images = fixture(async (endpoint, data) => {
    assert.equal(endpoint, '/pm/uploads')
    const file = data.get('file')
    assert.equal(file.name, 'image.png')
    sent.push(await file.text())
    return { data: { url: url(sent.length) } }
  })
  const files = ['first', 'second'].map(s => new File([s], '', { type: 'image/png' }))
  const finished = Promise.withResolvers()
  let stopped = false, prevented = false
  images.paste({
    clipboardData: { files },
    preventDefault() { prevented = true },
    stopImmediatePropagation() { stopped = true },
  }, src => {
    inserted.push(src)
    if (inserted.length === 2) finished.resolve()
  })
  assert.ok(stopped && prevented && images.uploading.value)
  await finished.promise
  await new Promise(resolve => setTimeout(resolve, 0))
  assert.equal(images.uploading.value, false)
  assert.deepEqual(sent, ['first', 'second'])
  assert.deepEqual(inserted, [url(1), url(2)])
  assert.deepEqual(images.warnings, [])
})

test('외부 주소와 실패한 업로드는 삽입하지 않고 텍스트 붙여넣기를 가로채지 않는다', async () => {
  const images = fixture(async () => { throw new Error('upload failed') })
  images.paste({ clipboardData: { files: [], getData: () => '' } }, assert.fail)
  await images.add([images.dataUrlToBlob('data:image/png;base64,YQ==')], assert.fail)
  assert.equal(images.warnings.length, 1)
  assert.equal(images.isPlanImage(url(1)), true)
  for (const source of ['https://example.org' + url(1), url(1) + '.html', '/api/uploads/pm/../test.png', 'data:image/png;base64,YQ==']) {
    assert.equal(images.isPlanImage(source), false)
  }
})
