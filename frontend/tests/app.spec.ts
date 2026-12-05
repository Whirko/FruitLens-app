import { expect, test, type Download, type Page } from '@playwright/test'
import { readFile } from 'node:fs/promises'
import path from 'node:path'

const example = (fruit: string) => path.resolve('..', 'examples', 'public', fruit + '.jpg')
const field = (page: Page, name: string) => page.getByLabel(name + ', масса в граммах')
const upload = (page: Page) => page.getByLabel('Файл фотографии')

async function exportedIds(download: Download, format: string): Promise<Set<string>> {
  const contents = await readFile((await download.path())!, 'utf8')
  return new Set(format === 'JSON'
    ? JSON.parse(contents).map((scene: { id: string }) => scene.id)
    : contents.trim().split(/\r?\n/).slice(1).map(row => row.split(',')[0]))
}

async function navigate(page: Page, name: string) {
  await page
    .getByRole('navigation', { name: 'Разделы' })
    .getByRole('link', { name, exact: true })
    .click()
}

async function fits(page: Page) {
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(
    true,
  )
}

// Compose the 960 × 440 mixed-scene fixture from the public examples.
async function mixedPhoto(page: Page) {
  const sources = await Promise.all(
    ['apple', 'banana'].map(
      async (name) =>
        'data:image/jpeg;base64,' + (await readFile(example(name))).toString('base64'),
    ),
  )
  const encoded = await page.evaluate(async (urls) => {
    const images = await Promise.all(
      urls.map(async (url) => {
        const image = new Image()
        image.src = url
        await image.decode()
        return image
      }),
    )
    const canvas = document.createElement('canvas')
    canvas.width = 960
    canvas.height = 440
    const ctx = canvas.getContext('2d')!
    ctx.fillStyle = 'white'
    ctx.fillRect(0, 0, 960, 440)
    for (const [image, left, width] of [
      [images[0], 0, 295],
      [images[0], 300, 295],
      [images[1], 605, 355],
    ] as const) {
      const scale = Math.min(width / image.naturalWidth, 380 / image.naturalHeight)
      const height = image.naturalHeight * scale
      ctx.drawImage(image, left, (440 - height) / 2, image.naturalWidth * scale, height)
    }
    return canvas.toDataURL('image/jpeg', 0.96).split(',')[1]
  }, sources)
  return { name: 'mixed.jpg', mimeType: 'image/jpeg', buffer: Buffer.from(encoded, 'base64') }
}

test('Справочник на главной, тема, цели, ручная порция и печать статистики', async ({
  page,
}, info) => {
  const errors: string[] = []
  page.on('pageerror', (e) => errors.push(e.message))
  await page.goto('/')
  await expect(page.getByRole('heading', { name: 'Сканер фруктов' })).toBeVisible()
  await expect(page.getByRole('button', { name: 'Загрузить фото' })).toBeVisible()
  await expect(page.getByRole('navigation').getByRole('link')).toHaveCount(4)
  await expect(page.getByRole('link', { name: /История|Справочник/ })).toHaveCount(0)
  await expect(page.getByText('Локальное приложение')).toHaveCount(0)
  await expect(page.locator('.fruit-tile')).toHaveCount(4)
  await fits(page)
  for (const [name, id] of [
    ['Яблоко', '171688'],
    ['Банан', '173944'],
    ['Груша', '169118'],
    ['Апельсин', '169097'],
  ]) {
    const trigger = page.getByRole('button', { name: 'Открыть карточку: ' + name })
    await trigger.focus()
    await page.keyboard.press('Enter')
    const dialog = page.getByRole('dialog', { name })
    await expect(dialog).toContainText('На 100 г')
    await expect(dialog.getByText('Белки', { exact: true })).toBeVisible()
    await dialog.locator('summary').click()
    await expect(dialog.getByText('Витамин C', { exact: true })).toBeVisible()
    await expect(dialog.getByRole('link', { name: new RegExp(id) })).toHaveAttribute(
      'href',
      new RegExp(id),
    )
    await page.keyboard.press('Escape')
    await expect(dialog).toHaveCount(0)
    await expect(trigger).toBeFocused()
  }
  await page.getByRole('button', { name: 'Включить тёмную тему' }).click()
  await page.reload()
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark')
  await page.getByRole('button', { name: 'Цели дня' }).click()
  await page.getByLabel('Энергия, ккал').fill('1700')
  await page.getByRole('button', { name: 'Сохранить цели' }).click()
  await expect(page.locator('.metric-kcal')).toContainText(/Цель 1\s700 ккал/)
  await navigate(page, 'Дневник')
  const date = info.project.name === 'mobile' ? '2026-03-16' : '2026-03-15'
  await page.getByLabel('Дата дневника').fill(date)
  await page.getByRole('button', { name: 'Записать порцию' }).click()
  for (const name of ['Яблоко', 'Банан', 'Груша', 'Апельсин'])
    await expect(field(page, name)).toHaveValue('')
  await expect(page.getByRole('button', { name: 'Сохранить порцию' })).toBeDisabled()
  await field(page, 'Яблоко').fill('150')
  await expect(page.getByLabel('Общая калорийность')).toHaveText('78 ккал')
  await page.getByRole('button', { name: 'Сохранить порцию' }).click()
  await expect(page.locator('.entry-list')).toContainText('150 г')
  await navigate(page, 'Статистика')
  await page.getByRole('button', { name: 'День', exact: true }).click()
  await page.getByLabel('Дата', { exact: true }).fill(date)
  await expect(page.locator('.amount').first()).toHaveText('78ккал')
  await page.getByRole('button', { name: 'Неделя', exact: true }).click()
  await expect(page.locator('.recharts-wrapper')).toBeVisible()
  await fits(page)
  await page.emulateMedia({ media: 'print' })
  await expect(page.getByRole('region', { name: 'Отчёт для печати' })).toBeVisible()
  await expect(page.locator('.print-report tbody tr')).toHaveCount(7)
  const pdf = await page.pdf({ path: info.outputPath('nutrition.pdf'), format: 'A4' })
  expect(pdf.subarray(0, 5).toString()).toBe('%PDF-')
  expect(errors).toEqual([])
})

test('Загрузка с главной, ошибки файла, отображение детекций, сохранение снимка и экспорт', async ({
  page,
}, info) => {
  await page.goto('/')
  const file = upload(page)
  const chooser = page.waitForEvent('filechooser')
  await page.getByRole('button', { name: 'Загрузить фото' }).click()
  await (
    await chooser
  ).setFiles({ name: 'empty.png', mimeType: 'image/png', buffer: Buffer.alloc(0) })
  await expect(page.getByRole('alert')).toContainText('Файл пуст')
  await expect(page.getByLabel('Снимок с камеры')).toHaveAttribute('capture', 'environment')
  await file.setInputFiles({
    name: 'invalid.png',
    mimeType: 'image/png',
    buffer: Buffer.from('bad'),
  })
  await expect(page.getByRole('alert')).toContainText('Не удалось прочитать изображение')
  await file.setInputFiles({
    name: 'unsupported.gif', mimeType: 'image/gif',
    buffer: Buffer.from('R0lGODlhAQABAIAAAAAAAP///ywAAAAAAQABAAACAUwAOw==', 'base64'),
  })
  await expect(page.getByRole('alert')).toContainText('Поддерживаются только фотографии JPEG и PNG')
  await file.setInputFiles(example('apple'))
  await expect(page.getByText('Оценка ≈ 182 г')).toBeVisible({ timeout: 60000 })
  await expect(field(page, 'Яблоко')).toHaveValue('182')
  await expect(page.getByRole('button', { name: 'Сохранить порцию' })).toBeEnabled()
  await expect(page.locator('.mass-field input')).toHaveCount(1)
  await expect(page.getByText('Масса приблизительная.')).toBeVisible()
  const object = page.getByRole('button', { name: 'Выделить объект 1, Яблоко' })
  await expect(page.locator('.objects-head small')).toHaveText('Яблоко × 1 · Банан × 0 · Груша × 0 · Апельсин × 0')
  await object.click()
  await expect(object).toHaveAttribute('aria-pressed', 'true')
  await expect(page.locator('.box[data-active=true]')).toHaveCount(1)
  await page.getByRole('button', { name: 'Оригинал', exact: true }).click()
  await expect(page.locator('.box')).toHaveCount(0)
  await page.getByRole('button', { name: 'С рамками' }).click()
  await page.getByRole('button', { name: 'Рамка 1, Яблоко' }).click()
  await expect(object).toHaveAttribute('aria-pressed', 'true')
  const date = info.project.name === 'mobile' ? '2026-04-16' : '2026-04-15'
  await page.getByText('Сохранить только снимок', { exact: true }).click()
  await page.getByLabel('Дата снимка').fill(date)
  await page.getByRole('button', { name: 'Сохранить снимок', exact: true }).click()
  await expect(page.getByText('Снимок сохранён')).toBeVisible()
  await navigate(page, 'Дневник')
  await page.reload()
  await page.getByLabel('Дата дневника').fill(date)
  await page.locator('.saved-image-row').filter({ hasText: 'apple.jpg' }).click()
  const dialog = page.getByRole('dialog')
  await expect(dialog.locator('.objects-head small')).toHaveText('Яблоко × 1 · Банан × 0 · Груша × 0 · Апельсин × 0')
  await expect(dialog.locator('.box-apple')).toHaveCount(1)
  const href = await dialog.getByRole('link', { name: 'Скачать JSON' }).getAttribute('href')
  const selectedId = new URL(href!, page.url()).searchParams.get('scene_id')
  expect(selectedId).toBeTruthy()
  for (const format of ['CSV', 'JSON']) {
    const downloaded = page.waitForEvent('download')
    await dialog.getByRole('link', { name: 'Скачать ' + format }).click()
    expect(await exportedIds(await downloaded, format)).toEqual(new Set([selectedId]))
  }
  await dialog.getByRole('button', { name: 'Добавить порцию по снимку' }).click()
  await expect(page.getByText('Оценка ≈ 182 г')).toBeVisible()
  await expect(field(page, 'Яблоко')).toHaveValue('182')
  await field(page, 'Яблоко').fill('100')
  await page.getByRole('button', { name: 'Сохранить порцию' }).click()
  await expect(page.locator('.entry-list')).toContainText('100 г')
  const history = await (await page.request.get('/api/history')).json()
  const historyIds = new Set(history.map((scene: { id: string }) => scene.id))
  await page.getByText('Экспорт снимков', { exact: true }).click()
  for (const format of ['CSV', 'JSON']) {
    const downloaded = page.waitForEvent('download')
    await page.getByRole('link', { name: 'Скачать ' + format }).click()
    const download = await downloaded
    expect(download.suggestedFilename()).toBe('fruitlens-history.' + format.toLowerCase())
    expect(await exportedIds(download, format)).toEqual(historyIds)
  }
  await fits(page)
})

test('Пустой PNG даёт повторить сканирование и сохранить пустую сцену', async ({ page }) => {
  await page.goto('/#scanner')
  const blank = await page.evaluate(() => {
    const c = document.createElement('canvas')
    c.width = 240
    c.height = 120
    const ctx = c.getContext('2d')!
    ctx.fillStyle = 'white'
    ctx.fillRect(0, 0, 240, 120)
    return c.toDataURL('image/png').split(',')[1]
  })
  await upload(page).setInputFiles({
    name: 'blank-fixture.png',
    mimeType: 'image/png',
    buffer: Buffer.from(blank, 'base64'),
  })
  await expect(page.getByRole('heading', { name: 'Фрукты не найдены' })).toBeVisible({
    timeout: 60000,
  })
  await expect(page.locator('.mass-field input')).toHaveCount(0)
  await expect(page.locator('.objects-head small')).toHaveText('Яблоко × 0 · Банан × 0 · Груша × 0 · Апельсин × 0')
  await expect(page.locator('.object-row')).toHaveCount(0)
  await expect(page.getByRole('button', { name: 'Сохранить порцию' })).toHaveCount(0)
  await page.getByText('Сохранить только снимок', { exact: true }).click()
  await page.getByRole('button', { name: 'Сохранить снимок', exact: true }).click()
  await expect(page.getByText('Снимок сохранён')).toBeVisible()
  const url = await page.getByRole('link', { name: 'Скачать CSV' }).getAttribute('href')
  const text = await (await page.request.get(url!)).text()
  expect(text).toContain('blank-fixture.png')
  await page.getByRole('button', { name: 'Попробовать ещё раз' }).click()
  await expect(page.getByRole('heading', { name: 'Добавьте снимок' })).toBeVisible()
  await expect(page.getByRole('button', { name: 'Снять фото' })).toBeEnabled()
})

test('Два яблока и банан: средняя масса, правка КБЖУ и сохранение сцены', async ({
  page,
}, info) => {
  await page.goto('/#scanner')
  await upload(page).setInputFiles(await mixedPhoto(page))
  const apple = field(page, 'Яблоко'),
    banana = field(page, 'Банан')
  await expect(page.getByText('Оценка ≈ 364 г')).toBeVisible({ timeout: 60000 })
  await expect(page.getByText('Оценка ≈ 118 г')).toBeVisible()
  await expect(apple).toHaveValue('364')
  await expect(banana).toHaveValue('118')
  await expect(page.getByRole('button', { name: 'Сохранить порцию' })).toBeEnabled()
  await expect(field(page, 'Груша')).toHaveCount(0)
  await expect(field(page, 'Апельсин')).toHaveCount(0)
  await expect(page.locator('.objects-head small')).toHaveText('Яблоко × 2 · Банан × 1 · Груша × 0 · Апельсин × 0')
  await expect(page.locator('.box-apple')).toHaveCount(2)
  await expect(page.locator('.box-banana')).toHaveCount(1)
  await expect(page.getByLabel('Общая калорийность')).toHaveText('294,3 ккал')
  if (info.project.name === 'mobile') {
    await page.getByRole('button', { name: 'К порции' }).click()
    await expect(page.getByRole('heading', { name: 'Ваша порция' })).toBeFocused()
  }
  for (const value of ['-2', 'NaN', '1e8', '10001', '0,0001']) {
    await apple.fill(value)
    await expect(apple).toHaveAttribute('aria-invalid', 'true')
    await expect(page.getByRole('button', { name: 'Сохранить порцию' })).toBeDisabled()
  }
  await apple.fill('0')
  await banana.fill('')
  await expect(page.getByRole('button', { name: 'Сохранить порцию' })).toBeDisabled()
  await apple.fill('50,5')
  await banana.fill('200')
  await expect(page.getByLabel('Общая калорийность')).toHaveText('204,26 ккал')
  await apple.fill('50')
  await expect(page.getByLabel('Общая калорийность')).toHaveText('204 ккал')
  await expect(page.getByLabel('Энергия: Яблоко')).toContainText('26 ккал')
  await page.getByText('Клетчатка, сахара, витамины и минералы', { exact: true }).click()
  await expect(page.locator('.nutrient-list')).toContainText('769,5 мг')
  const day = info.project.name === 'mobile' ? '2026-07-14' : '2026-07-15'
  await page.getByLabel('Дата порции').fill(day)
  await fits(page)
  await page.getByRole('button', { name: 'Сохранить порцию' }).click()
  const meal = page.locator('.entry-list article')
  await expect(meal).toHaveCount(1)
  await expect(meal).toContainText('204 ккал')
  const diary = async () => (await page.request.get('/api/diary?date=' + day)).json()
  const [entry] = await diary()
  expect(entry.grams).toEqual({ apple: 50, banana: 200 })
  expect(entry.totals).toMatchObject({
    kcal: 204,
    protein: 2.31,
    fat: 0.745,
    carbs: 52.585,
    fiber: 6.4,
  })
  const url = '/api/export/json?scene_id=' + entry.scene_id
  const scene = await (await page.request.get(url)).text()
  expect(JSON.parse(scene)[0].counts).toEqual({ apple: 2, banana: 1, pear: 0, orange: 0 })
  await page.reload()
  await page.getByLabel('Дата дневника').fill(day)
  await meal.getByRole('button', { name: 'Изменить порцию' }).click()
  await expect(apple).toHaveValue('50')
  await expect(field(page, 'Груша')).toHaveCount(0)
  await banana.fill('100')
  await page.getByRole('button', { name: 'Сохранить изменения' }).click()
  await expect(meal).toContainText('115 ккал')
  expect((await diary())[0].id).toBe(entry.id)
  expect(await (await page.request.get(url)).text()).toBe(scene)
  await meal.getByRole('button', { name: 'Удалить порцию' }).click()
  await page.getByRole('dialog').getByRole('button', { name: 'Отмена' }).click()
  await expect(meal).toHaveCount(1)
  await meal.getByRole('button', { name: 'Удалить порцию' }).click()
  await page.getByRole('dialog').getByRole('button', { name: 'Удалить', exact: true }).click()
  await expect(meal).toHaveCount(0)
  await expect(page.locator('.saved-image-row')).toContainText('mixed.jpg')
})

test('Недоступный справочник блокирует сохранение порции', async ({ page }) => {
  await page.route('**/api/fruits', (route) =>
    route.fulfill({ status: 503, json: { detail: 'Справочник недоступен' } }),
  )
  await page.goto('/#diary')
  await page.getByRole('button', { name: 'Записать порцию' }).click()
  const dialog = page.getByRole('dialog')
  await expect(dialog.getByRole('alert')).toContainText('Расчёт недоступен')
  await expect(dialog.getByRole('button', { name: 'Сохранить порцию' })).toHaveCount(0)
  await expect(dialog).not.toContainText('0 ккал')
})

test('Поздний ответ справочника и повторное сканирование не переносят старые массы', async ({
  page,
}) => {
  let releaseCatalog!: () => void
  const wait = new Promise<void>((resolve) => {
    releaseCatalog = resolve
  })
  await page.route('**/api/fruits', async (route) => {
    await wait
    await route.continue()
  })
  await page.goto('/#scanner', { waitUntil: 'domcontentloaded' })
  await upload(page).setInputFiles(example('banana'))
  await expect(page.locator('.box-banana')).toBeVisible({ timeout: 60000 })
  releaseCatalog()
  await expect(page.getByText('Оценка ≈ 118 г')).toBeVisible()
  await expect(field(page, 'Банан')).toHaveValue('118')
  await field(page, 'Банан').fill('77')
  await page.getByRole('button', { name: 'Новый снимок' }).click()
  await upload(page).setInputFiles(example('apple'))
  await expect(page.getByText('Оценка ≈ 182 г')).toBeVisible()
  await expect(field(page, 'Яблоко')).toHaveValue('182')
  await expect(field(page, 'Банан')).toHaveCount(0)
})

test('Старая смешанная запись сохраняет добавленный вручную вид и исходную дату снимка', async ({
  page,
}, info) => {
  const [day, nextDay] =
    info.project.name === 'mobile' ? ['2026-02-14', '2026-02-15'] : ['2026-02-12', '2026-02-13']
  const scan = await page.request.post('/api/scan', {
    multipart: {
      file: {
        name: 'banana.jpg',
        mimeType: 'image/jpeg',
        buffer: await readFile(example('banana')),
      },
    },
  })
  expect(scan.ok()).toBe(true)
  const scene = await scan.json()
  expect(scene.counts).toEqual({ apple: 0, banana: 1, pear: 0, orange: 0 })
  const saved = await page.request.post('/api/diary', {
    data: {
      grams: { apple: 50, banana: 100 },
      date: day,
      save_scene: { scan_id: scene.id, date: day },
    },
  })
  expect(saved.ok()).toBe(true)
  const entry = await saved.json()
  await page.goto('/#diary')
  await page.getByLabel('Дата дневника').fill(day)
  await page.getByRole('button', { name: 'Изменить порцию' }).click()
  await expect(field(page, 'Яблоко')).toHaveValue('50')
  await expect(field(page, 'Банан')).toHaveValue('100')
  await expect(field(page, 'Груша')).toHaveCount(0)
  await page.getByLabel('Дата порции').fill(nextDay)
  // The calories are unchanged: waiting for their text can match the old diary row.
  const update = page.waitForResponse(
    (response) => response.request().method() === 'PUT' &&
      new URL(response.url()).pathname === '/api/diary/' + entry.id,
  )
  await page.getByRole('button', { name: 'Сохранить изменения' }).click()
  expect((await update).ok()).toBe(true)
  await expect(page.getByRole('dialog')).toHaveCount(0)
  await expect(page.getByLabel('Дата дневника')).toHaveValue(nextDay)
  await expect(page.locator('.entry-list article')).toContainText('115 ккал')
  const persisted = await (await page.request.get('/api/diary?date=' + nextDay)).json()
  expect(persisted[0]).toMatchObject({
    id: entry.id,
    grams: { apple: 50, banana: 100 },
    scene_id: scene.id,
  })
  await page.getByLabel('Дата дневника').fill(day)
  await page.locator('.saved-image-row').click()
  await expect(page.getByRole('dialog').locator('.box-banana')).toHaveCount(1)
})
