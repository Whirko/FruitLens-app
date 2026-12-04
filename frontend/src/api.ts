export const fruitNames = {
  apple: 'Яблоко',
  banana: 'Банан',
  pear: 'Груша',
  orange: 'Апельсин',
} as const
export type ClassName = keyof typeof fruitNames
export const classes = Object.keys(fruitNames) as ClassName[]
export const macros = ['kcal', 'protein', 'fat', 'carbs'] as const
export type Macro = (typeof macros)[number]
export type Goals = Record<Macro, number>
export type Nutrients = Goals & Record<string, number>
export interface Fruit {
  class_name: ClassName
  name: string
  fdc_id: number
  typical_edible_g: number
  source_url: string
  per100: Nutrients
  units: Record<string, string>
}
export interface Detection {
  class_name: ClassName
  confidence: number
  bbox: [number, number, number, number]
}
export interface Scene {
  id: string
  filename: string
  date: string
  created_at: string
  image_url: string
  width: number
  height: number
  detections: Detection[]
  counts: Record<ClassName, number>
  saved: boolean
}
export interface Entry {
  id: string
  date: string
  created_at: string
  scene_id: string | null
  grams: Partial<Record<ClassName, number>>
  totals: Nutrients
}
export interface Day extends Goals {
  date: string
}
export interface Stats {
  days: Day[]
  totals: Nutrients
}
export const nutrientNames: Record<string, string> = {
  kcal: 'Энергия',
  protein: 'Белки',
  fat: 'Жиры',
  carbs: 'Углеводы',
  fiber: 'Клетчатка',
  sugar: 'Сахар',
  vitamin_c: 'Витамин C',
  vitamin_a: 'Витамин A',
  vitamin_e: 'Витамин E',
  vitamin_k: 'Витамин K',
  vitamin_b1: 'Витамин B1',
  vitamin_b2: 'Витамин B2',
  vitamin_b3: 'Витамин B3',
  vitamin_b5: 'Витамин B5',
  vitamin_b12: 'Витамин B12',
  vitamin_d: 'Витамин D',
  vitamin_b6: 'Витамин B6',
  folate: 'Фолаты',
  calcium: 'Кальций',
  iron: 'Железо',
  magnesium: 'Магний',
  phosphorus: 'Фосфор',
  potassium: 'Калий',
  sodium: 'Натрий',
  zinc: 'Цинк',
  copper: 'Медь',
  manganese: 'Марганец',
  selenium: 'Селен',
}
export const unitNames: Record<string, string> = {
  kcal: 'ккал',
  g: 'г',
  mg: 'мг',
  µg: 'мкг',
  ug: 'мкг',
}
export function today() {
  return localDate(new Date())
}
export function localDate(d: Date) {
  return [
    d.getFullYear(),
    String(d.getMonth() + 1).padStart(2, '0'),
    String(d.getDate()).padStart(2, '0'),
  ].join('-')
}
export function displayDate(
  date: string,
  options: Intl.DateTimeFormatOptions = { day: 'numeric', month: 'long' },
) {
  return new Date(date + 'T12:00:00').toLocaleDateString('ru-RU', options)
}
export const fmt = (n: number) => n.toLocaleString('ru-RU', { maximumFractionDigits: 2 })
export async function api<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response
  try {
    response = await fetch('/api' + path, init)
  } catch {
    throw new Error('Нет связи с приложением. Проверьте запуск локального сервера.')
  }
  if (!response.ok) {
    const body = await response.json().catch(() => ({}))
    throw new Error(
      typeof body.detail === 'string'
        ? body.detail
        : 'Не удалось выполнить запрос. Проверьте введённые данные и доступность сервера.',
    )
  }
  return response.status === 204 ? (undefined as T) : response.json()
}
export function jsonBody(value: unknown, method = 'POST'): RequestInit {
  return { method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(value) }
}
export const errorText = (e: unknown) =>
  e instanceof Error ? e.message : 'Не удалось выполнить действие.'
export const exportUrl = (format: string, id?: string) =>
  '/api/export/' + format + (id ? '?scene_id=' + encodeURIComponent(id) : '')
