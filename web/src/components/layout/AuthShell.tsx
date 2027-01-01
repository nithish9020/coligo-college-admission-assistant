import React from 'react'
import { ColigoLogo } from '@/components/brand/ColigoLogo'

export type AuthShellProps = {
  children: React.ReactNode
}

/** Sign-in and password screens: the name, then the form, on the plain canvas. */
export const AuthShell: React.FC<AuthShellProps> = ({ children }) => (
  <div className='flex min-h-screen w-full flex-col page-wash font-sans antialiased'>
    <header className='px-8 pt-8'>
      <ColigoLogo />
    </header>
    <main className='flex flex-1 items-center justify-center px-6 py-14'>
      <div className='w-full max-w-[420px] surface px-8 py-9'>{children}</div>
    </main>
  </div>
)

export default AuthShell
