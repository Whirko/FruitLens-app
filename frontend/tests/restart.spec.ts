import { expect, test, type Page } from '@playwright/test'
import { execFileSync, spawn } from 'node:child_process'
import { once } from 'node:events'
import path from 'node:path'

const python = process.env.FRUITLENS_PYTHON ||
  path.resolve('..', '.venv-app', process.platform === 'win32' ? 'Scripts/python.exe' : 'bin/python')

// The stored JPEG is landscape. After orientation 6 its coloured patch occupies
// [20, 40, 120, 160] on the 160 × 240 portrait returned by the scanner.
function portrait() {
  return execFileSync(python, ['-c', [
    'from PIL import Image',
    'import sys',
    'im = Image.new("RGB", (160, 240), "white")',
    'im.paste("green", (20, 40, 120, 160))',
    'exif = Image.Exif()',
    'exif[274] = 6',
    'im.transpose(Image.Transpose.ROTATE_90).save(sys.stdout.buffer, "JPEG", exif=exif)',
  ].join('\n')])
}

async function withServer(directory: string, run: (url: string) => Promise<void>) {
  const child = spawn(python, ['tests/server.py', '--data-dir', directory, '--port', '0'])
  const closed = once(child, 'close')
  try {
    let log = ''
    for await (const chunk of child.stderr) {
      log += chunk.toString()
      const address = log.match(/Uvicorn running on (http:\/\/127\.0\.0\.1:\d+)/)
      if (address) {
        await run(address[1])
        return
      }
    }
    throw new Error(log)
  } finally {
    child.kill()
    await closed
  }
}

async function checkPortrait(page: Page) {
  const image = page.locator('.overlay-photo img')
  await image.evaluate((img: HTMLImageElement) => img.decode())
  const frame = (await image.boundingBox())!
  expect(Math.abs(frame.height - frame.width * 1.5)).toBeLessThan(2)
  const box = (await page.locator('.box-pear').boundingBox())!
  for (const [actual, expected] of [
    [box.x, frame.x + frame.width * 20 / 160], [box.y, frame.y + frame.height * 40 / 240],
    [box.width, frame.width * 100 / 160], [box.height, frame.height * 120 / 240],
  ]) expect(Math.abs(actual - expected)).toBeLessThan(2)
  await expect(page.locator('.objects-head small')).toHaveText('Яблоко × 0 · Банан × 0 · Груша × 1 · Апельсин × 0')
  await expect(page.locator('.object-row')).toContainText('Груша')
  await expect(page.locator('.confidence')).toContainText('91%')
}

test('EXIF-портрет и исходная сцена после остановки процесса', async ({ page }, info) => {
  const db = info.outputPath('db')
  const date = '2026-05-04'
  const bytes = portrait()
  let id = ''
  await withServer(db, async url => {
    await page.goto(url + '/#scanner')
    await page.getByLabel('Файл фотографии').setInputFiles({
      name: 'portrait.jpg', mimeType: 'image/jpeg', buffer: bytes,
    })
    await expect(page.getByLabel('Груша, масса в граммах')).toHaveValue('178')
    await expect(page.getByLabel('Общая калорийность')).toHaveText('101,46 ккал')
    await checkPortrait(page)
    await page.getByText('Сохранить только снимок', { exact: true }).click()
    await page.getByLabel('Дата снимка').fill(date)
    await page.getByRole('button', { name: 'Сохранить снимок', exact: true }).click()
    await expect(page.getByText('Снимок сохранён')).toBeVisible()
    const [scene] = await (await page.request.get(url + '/api/history')).json()
    id = scene.id
  })
  await withServer(db, async url => {
    await page.goto(url + '/#diary')
    expect(await (await page.request.get(url + '/api/diary')).json()).toEqual([])
    await page.getByLabel('Дата дневника').fill(date)
    await page.locator('.saved-image-row').filter({ hasText: 'portrait.jpg' }).click()
    await expect(page.getByRole('dialog')).toBeVisible()
    await checkPortrait(page)
    const scene = await (await page.request.get(url + '/api/history/' + id)).json()
    expect(scene).toMatchObject({ date, width: 160, height: 240, detections: [
      { class_name: 'pear', confidence: 0.91, bbox: [20, 40, 120, 160] },
    ] })
    expect(await (await page.request.get(url + scene.image_url)).body()).toEqual(bytes)
  })
})
