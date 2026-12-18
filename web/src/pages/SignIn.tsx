import { type FormEvent, useEffect, useRef, useState } from 'react'
import { Link, Navigate, useNavigate, useSearchParams } from 'react-router'

import { ApiError, completeSignIn, requestSignIn } from '../api'
import { useAuth } from '../auth/context'
import { ArrowLeftIcon, MailIcon, RedrawIcon } from '../components/icons'
import { Button } from '../components/ui/Button'
import { buttonClass } from '../components/ui/buttonClass'
import { TextField } from '../components/ui/TextField'
import { AuthLayout } from '../layouts/AuthLayout'
import { eventsPath } from '../paths'

/** ``/sign-in``: ask for a sign-in link; ``/sign-in?token=…`` (the link) completes sign-in. */
export function SignIn() {
  const [params] = useSearchParams()
  const token = params.get('token')
  return <AuthLayout>{token ? <CompleteSignIn key={token} token={token} /> : <RequestLink />}</AuthLayout>
}

const TRY_AGAIN = "That didn't work. Try again in a moment."

/** Why asking for a link failed: too many asked for lately (the API says how long to wait), or
 * anything else. */
function failureOf(error: unknown): string {
  if (!(error instanceof ApiError) || error.status !== 429) return TRY_AGAIN
  const { retry_after: seconds } = (error.details ?? {}) as { retry_after?: number }
  const minutes = Math.max(1, Math.ceil((seconds ?? 60) / 60))
  return `Too many sign-in links were asked for. Try again in ${minutes} ${minutes === 1 ? 'minute' : 'minutes'}.`
}

/** Screen 2.1, then 2.2 once the link is on its way. */
function RequestLink() {
  const { account } = useAuth()
  const [email, setEmail] = useState('')
  const [state, setState] = useState<'idle' | 'sending' | 'sent' | 'failed'>('idle')
  const [failure, setFailure] = useState(TRY_AGAIN)

  if (account) return <Navigate to={eventsPath} replace />

  const send = async () => {
    setState('sending')
    try {
      await requestSignIn(email)
      setState('sent')
    } catch (error) {
      setFailure(failureOf(error))
      setState('failed')
    }
  }

  if (state === 'sent') {
    return <CheckEmail email={email} onChangeEmail={() => setState('idle')} />
  }
  const submit = (event: FormEvent) => {
    event.preventDefault()
    void send()
  }
  return (
    <>
      <div className="auth__heading">
        <h1 className="display">Sign in</h1>
        <p className="lead">We’ll email you a link. No password to remember.</p>
      </div>
      <form className="auth__form" onSubmit={submit}>
        <TextField
          label="Email"
          id="email"
          type="email"
          autoComplete="email"
          placeholder="you@example.org"
          required
          value={email}
          onChange={(event) => setEmail(event.target.value)}
        />
        <Button type="submit" className="auth__primary" disabled={state === 'sending'}>
          Email me a sign-in link
        </Button>
        {state === 'failed' && (
          <p role="alert" className="alert">
            {failure}
          </p>
        )}
      </form>
      <p className="small muted">
        New here? The same link creates your account. Events up to 1,000 entries are free;{' '}
        <Link to="/pricing">see pricing</Link>.
      </p>
    </>
  )
}

/** Screen 2.2. */
function CheckEmail({ email, onChangeEmail }: { email: string; onChangeEmail: () => void }) {
  const [resend, setResend] = useState<'idle' | 'sending' | 'sent' | 'failed'>('idle')
  const [failure, setFailure] = useState(TRY_AGAIN)

  const sendAgain = async () => {
    setResend('sending')
    try {
      await requestSignIn(email)
      setResend('sent')
    } catch (error) {
      setFailure(failureOf(error))
      setResend('failed')
    }
  }

  return (
    <>
      <div className="auth__tile">
        <MailIcon />
      </div>
      <div className="auth__heading">
        <h1 className="display">Check your email</h1>
        <p className="lead">
          We sent a sign-in link to <strong>{email}</strong>. It works once and expires in 15
          minutes.
        </p>
      </div>
      <div className="auth__actions">
        <Button variant="secondary" onClick={onChangeEmail}>
          <ArrowLeftIcon />
          Use a different email
        </Button>
        <Button variant="ghost" disabled={resend === 'sending'} onClick={() => void sendAgain()}>
          <RedrawIcon />
          Send it again
        </Button>
      </div>
      <p role="status" className={resend === 'failed' ? 'alert' : 'small muted'}>
        {resend === 'sent' && 'Sent again. The newest link is the one to use.'}
        {resend === 'failed' && failure}
      </p>
    </>
  )
}

function CompleteSignIn({ token }: { token: string }) {
  const { setAccount } = useAuth()
  const navigate = useNavigate()
  const [error, setError] = useState<string | null>(null)
  const started = useRef(false)

  useEffect(() => {
    if (started.current) return // a link works once: don't spend it twice in StrictMode
    started.current = true
    completeSignIn(token)
      .then((account) => {
        setAccount(account)
        navigate(eventsPath, { replace: true })
      })
      .catch((caught: unknown) => {
        setError(
          caught instanceof ApiError && caught.code === 'invalid_sign_in_link'
            ? 'This sign-in link has expired or was already used.'
            : "Signing in didn't work. Try again in a moment.",
        )
      })
  }, [token, setAccount, navigate])

  if (!error) {
    return (
      <div className="auth__heading" aria-busy="true">
        <h1 className="display">Signing you in…</h1>
      </div>
    )
  }
  return (
    <>
      <div className="auth__heading">
        <h1 className="display">That link didn’t work</h1>
        <p role="alert" className="lead">
          {error}
        </p>
      </div>
      <div className="auth__actions">
        <Link to="/sign-in" replace className={buttonClass()}>
          Get a new link
        </Link>
      </div>
    </>
  )
}
