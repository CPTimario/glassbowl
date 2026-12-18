import { MoonIcon, SunIcon } from '../components/icons'
import { useTheme } from './theme'

/** The round sun/moon button at the end of every top bar (Penpot, Components → theme toggle):
 * light shows a moon, dark a sun, each naming the theme it switches to. */
export function ThemeToggle() {
  const { theme, toggle } = useTheme()
  const next = theme === 'dark' ? 'light' : 'dark'
  return (
    <button type="button" className="theme-toggle" aria-label={`Switch to ${next} theme`} onClick={toggle}>
      {theme === 'dark' ? <SunIcon size={22} /> : <MoonIcon size={22} />}
    </button>
  )
}
