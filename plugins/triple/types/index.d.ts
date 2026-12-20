export type Entry = { kind: 'heard' | 'done' | 'note'; text: string }

declare module 'claude-code' {
  interface PluginState {
    triple: {
      live: boolean
      speak: boolean
      mode: string
      state: string
      note: string
      history: Shaped<Entry[]>
    }
  }
}
