import { useEventBus, type EventBusKey } from '@vueuse/core'
import { reactive } from 'vue'
import { setAssetPortrait, type Asset } from '@/api/assets'

export type AssetPortraitState = Pick<Asset, 'id' | 'revision' | 'isFictionalPerson'>
const portraitChanged: EventBusKey<AssetPortraitState> = Symbol('portraitChanged')
const pending = reactive(new Map<string, boolean>())

export function publishAssetPortrait(asset: AssetPortraitState) {
  useEventBus(portraitChanged).emit(asset)
}

export function useAssetPortrait(onSaved: (asset: AssetPortraitState) => void) {
  const changes = useEventBus(portraitChanged)
  changes.on(onSaved)

  async function save(asset: Pick<Asset, 'id' | 'allowedActions'> & { revision?: string }, portrait: boolean) {
    if (!asset.revision || !asset.allowedActions?.includes('asset:edit') || pending.has(asset.id)) return
    pending.set(asset.id, portrait)
    try {
      const { data } = await setAssetPortrait(asset.id, asset.revision, portrait)
      changes.emit(data)
      return data
    } finally {
      pending.delete(asset.id)
    }
  }

  return { pending, save }
}
