import { useState, type FormEvent } from 'react'
import { Navigate } from '@tanstack/react-router'
import { toast } from 'sonner'
import { ArrowRight, AtSign, CircleAlert, Eye, EyeOff, LockKeyhole } from 'lucide-react'
import { AuthShell } from '@/components/layout/AuthShell'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogTitle } from '@/components/ui/dialog'
import { Field } from '@/components/common/Field'
import { Input } from '@/components/ui/input'
import { errorText } from '@/lib/api'
import { useAuthStore, useSession } from '@/store/useAuthStore'

const ErrorNote = ({ text }: { text: string }) => (
  <div
    role='alert'
    className='flex items-start gap-3 rounded-3xl border border-fail/20 bg-fail-soft p-4 text-[13px] text-fail'
  >
    <CircleAlert className='mt-0.5 h-4 w-4 shrink-0' />
    <span className='font-medium'>{text}</span>
  </div>
)

export const LoginPage = () => {
  const { user, ready } = useSession()
  const login = useAuthStore((s) => s.login)
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [shown, setShown] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  if (ready && user) return <Navigate to='/' />

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    setBusy(true)
    setError('')
    try {
      await login(email.trim(), password)
    } catch (e) {
      setError(errorText(e))
    } finally {
      setBusy(false)
    }
  }

  return (
    <AuthShell>
      <h1 className='t-display mb-1'>Sign in</h1>
      <p className='mb-6 text-[13px] text-ink-muted'>For college and admission staff.</p>
      <form onSubmit={(e) => void submit(e)} className='flex flex-col gap-4'>
        {error && <ErrorNote text={error} />}
        <label className='flex flex-col gap-2 text-[12.5px] font-semibold text-ink/80'>
          Email
          <span className='relative flex items-center'>
            <AtSign className='pointer-events-none absolute left-4 h-4 w-4 text-ink-faint' />
            <Input
              type='email'
              autoComplete='email'
              required
              autoFocus
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              className='h-12 rounded-full pl-11 text-[15px] font-normal'
            />
          </span>
        </label>
        <label className='flex flex-col gap-2 text-[12.5px] font-semibold text-ink/80'>
          Password
          <span className='relative flex items-center'>
            <LockKeyhole className='pointer-events-none absolute left-4 h-4 w-4 text-ink-faint' />
            <Input
              type={shown ? 'text' : 'password'}
              autoComplete='current-password'
              required
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className='h-12 rounded-full pr-12 pl-11 text-[15px] font-normal'
            />
            <button
              type='button'
              aria-label={shown ? 'Hide password' : 'Show password'}
              onClick={() => setShown(!shown)}
              className='absolute right-2 flex h-8 w-8 cursor-pointer items-center justify-center rounded-full text-ink-faint hover:bg-hover hover:text-ink'
            >
              {shown ? <EyeOff className='h-4 w-4' /> : <Eye className='h-4 w-4' />}
            </button>
          </span>
        </label>
        <Button type='submit' size='lg' disabled={busy} className='mt-2 w-full'>
          {busy ? 'Signing in…' : 'Sign in'}
          <ArrowRight />
        </Button>
      </form>
      <p className='mt-5 text-center text-[12.5px] text-ink-muted'>
        Forgot your password? Ask your college admin to reset it.
      </p>
    </AuthShell>
  )
}

const PasswordForm = ({ onDone }: { onDone: () => void }) => {
  const changePassword = useAuthStore((s) => s.changePassword)
  const [form, setForm] = useState({ current: '', next: '', again: '' })
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const field = (key: keyof typeof form) => ({
    type: 'password',
    required: true,
    value: form[key],
    onChange: (e: { target: { value: string } }) => setForm({ ...form, [key]: e.target.value })
  })

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    if (form.next !== form.again) return setError('The new passwords do not match')
    setBusy(true)
    setError('')
    try {
      await changePassword(form.current, form.next)
      toast.success('Password changed')
      onDone()
    } catch (e) {
      setError(errorText(e))
    } finally {
      setBusy(false)
    }
  }

  return (
    <form onSubmit={(e) => void submit(e)} className='flex flex-col gap-4'>
      {error && <ErrorNote text={error} />}
      <Field label='Current password' autoComplete='current-password' {...field('current')} />
      <Field
        label='New password'
        autoComplete='new-password'
        hint='At least 8 characters, with letters and numbers'
        {...field('next')}
      />
      <Field label='New password again' autoComplete='new-password' {...field('again')} />
      <Button type='submit' disabled={busy} className='mt-1'>
        Change password
      </Button>
    </form>
  )
}

/** Shown after the first sign-in or a reset, before anything else opens. */
export const ChangePasswordPage = () => {
  const { user, ready } = useSession()
  const logout = useAuthStore((s) => s.logout)
  if (ready && !user) return <Navigate to='/login' />
  if (user && !user.must_change_password) return <Navigate to='/' />
  return (
    <AuthShell>
      <h1 className='t-display mb-1'>Choose your own password</h1>
      <p className='mb-6 text-[13px] text-ink-muted'>
        The one you signed in with was set by someone else.
      </p>
      <PasswordForm onDone={() => undefined} />
      <button
        type='button'
        onClick={() => void logout()}
        className='mx-auto mt-5 block cursor-pointer text-[12.5px] text-ink-muted hover:text-ink'
      >
        Sign out
      </button>
    </AuthShell>
  )
}

export const ChangePasswordDialog = ({ onClose }: { onClose: () => void }) => (
  <Dialog open onOpenChange={(open) => !open && onClose()}>
    <DialogContent className='gap-5 sm:max-w-md'>
      <DialogTitle className='text-[18px]'>Change password</DialogTitle>
      <PasswordForm onDone={onClose} />
    </DialogContent>
  </Dialog>
)
