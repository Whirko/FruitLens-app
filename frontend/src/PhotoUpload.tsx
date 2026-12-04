import { useEffect, useRef, useState } from 'react'
import { Camera, Upload } from 'lucide-react'
import { api, errorText, type Scene } from './api'

export interface PhotoActions {
  choose: () => void
  camera: () => void
  scan: (file?: File) => void
  busy: boolean
}

export function UploadButtons({ actions }: { actions: PhotoActions }) {
  return (
    <div className="actions upload-buttons">
      <button className="primary" disabled={actions.busy} onClick={actions.choose}>
        <Upload size={18} />
        Загрузить фото
      </button>
      <button className="secondary" disabled={actions.busy} onClick={actions.camera}>
        <Camera size={19} />
        Снять фото
      </button>
    </div>
  )
}

type ScanState =
  | { phase: 'idle' }
  | { phase: 'scanning'; url: string; name: string }
  | { phase: 'error'; message: string }
  | { phase: 'result'; scene: Scene }

export function useScanner() {
  const [state, setState] = useState<ScanState>({ phase: 'idle' })
  const fileInput = useRef<HTMLInputElement>(null),
    cameraInput = useRef<HTMLInputElement>(null)
  const lock = useRef(false)
  const previewUrl = state.phase === 'scanning' ? state.url : ''
  useEffect(
    () => () => {
      if (previewUrl) URL.revokeObjectURL(previewUrl)
    },
    [previewUrl],
  )
  async function scan(file?: File) {
    if (!file || lock.current) return
    window.location.hash = 'scanner'
    if (!file.size || file.size > 16 * 1024 * 1024) {
      setState({
        phase: 'error',
        message: !file.size
          ? 'Файл пуст. Выберите фотографию JPEG или PNG.'
          : 'Файл превышает 16 МиБ. Выберите фотографию меньшего размера.',
      })
      return
    }
    const form = new FormData()
    form.append('file', file)
    lock.current = true
    setState({ phase: 'scanning', name: file.name, url: URL.createObjectURL(file) })
    try {
      setState({
        phase: 'result',
        scene: await api<Scene>('/scan', { method: 'POST', body: form }),
      })
    } catch (e) {
      setState({ phase: 'error', message: errorText(e) })
    } finally {
      lock.current = false
    }
  }
  function accept(file: HTMLInputElement) {
    void scan(file.files?.[0])
    file.value = ''
  }
  const inputs = (
    <>
      <input
        hidden
        ref={fileInput}
        type="file"
        accept="image/jpeg,image/png"
        aria-label="Файл фотографии"
        onChange={(e) => accept(e.currentTarget)}
      />
      <input
        hidden
        ref={cameraInput}
        type="file"
        accept="image/jpeg,image/png"
        capture="environment"
        aria-label="Снимок с камеры"
        onChange={(e) => accept(e.currentTarget)}
      />
    </>
  )
  return {
    state,
    setState,
    inputs,
    scan,
    busy: state.phase === 'scanning',
    choose: () => fileInput.current?.click(),
    camera: () => cameraInput.current?.click(),
  }
}
