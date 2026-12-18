import { type FormEvent, useState } from 'react'
import { useNavigate } from 'react-router'

import { deleteAccount } from '../api'
import { useAuth } from '../auth/context'
import { Button } from '../components/ui/Button'
import { Dialog } from '../components/ui/Dialog'
import { TextField } from '../components/ui/TextField'
import { messageOf } from '../lib/errorMessages'

/** Deleting the signed-in account, confirmed by typing its email address. Afterwards the person
 * is signed out and back on the home page. */
export function DeleteAccountDialog({ email, onClose }: { email: string; onClose: () => void }) {
  const { setAccount } = useAuth()
  const navigate = useNavigate()
  const [typed, setTyped] = useState('')
  const [busy, setBusy] = useState(false)
  const [failure, setFailure] = useState<string | null>(null)
  const matches = typed.trim().toLowerCase() === email.toLowerCase()

  async function submit(event: FormEvent) {
    event.preventDefault()
    if (!matches) return
    setBusy(true)
    setFailure(null)
    try {
      await deleteAccount(typed)
      // Home first, once there: it's public, so being signed out there sends nobody to sign in.
      await navigate('/', { replace: true })
      setAccount(null)
    } catch (error) {
      setFailure(messageOf(error))
      setBusy(false)
    }
  }

  return (
    <Dialog title="Delete your account?" tone="danger" onClose={onClose}>
      <form className="dialog__form" onSubmit={submit}>
        <p>Your email address and sign-ins are deleted, and you lose access to every event you’re on.</p>
        <p className="small muted">
          Events you own stay only as public records anyone can check: their names and other private columns are
          deleted, and their operators lose access. The record shows this, without your email. You can’t undo it.
        </p>
        <TextField
          label={`Type ${email} to confirm`}
          type="email"
          autoComplete="off"
          value={typed}
          onChange={(event) => setTyped(event.target.value)}
        />
        {failure && (
          <p role="alert" className="alert">
            {failure}
          </p>
        )}
        <div className="dialog__actions">
          <Button type="submit" variant="danger" aria-busy={busy || undefined} disabled={busy || !matches}>
            Delete my account
          </Button>
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
        </div>
      </form>
    </Dialog>
  )
}
