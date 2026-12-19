import { relative, titleCase } from '../format'
import { html, type SafeHtml } from '../html'
import type { RangeKey, Session } from '../types'

const BRAND = `${import.meta.env.BASE_URL}brand/`

export const ROUTES = [
  { id: 'overview', label: 'Overview', icon: '◧' },
  { id: 'performance', label: 'Performance Metrics', icon: '↗' },
  { id: 'benchmark', label: 'Benchmark Evaluation', icon: '☑' },
  { id: 'retrieval', label: 'Retrieval Analytics', icon: '⌕' },
  { id: 'security', label: 'Security & Attacks', icon: '⛨' },
  { id: 'languages', label: 'Language Analytics', icon: 'अ' },
  { id: 'conversations', label: 'Conversation Analytics', icon: '❝' },
  { id: 'health', label: 'System Health', icon: '♥' },
  { id: 'settings', label: 'Settings', icon: '⚙' },
] as const

export type RouteId = (typeof ROUTES)[number]['id']

export function routeFromHash(hash: string): RouteId {
  const id = hash.replace(/^#\/?/, '').split(/[/?]/)[0]
  return (ROUTES.find((route) => route.id === id)?.id ?? 'overview') as RouteId
}

export type Connection = 'connected' | 'reconnecting' | 'disconnected'

export interface HeaderState {
  session: Session
  connection: Connection
  lastUpdated: string | null
  refreshSeconds: number
  paused: boolean
  pausedReason: string | null
  now: number
}

const CONNECTION_TEXT: Record<Connection, string> = {
  connected: 'Backend connected', reconnecting: 'Reconnecting…', disconnected: 'Backend disconnected',
}

export function header(state: HeaderState): SafeHtml {
  const system = state.session.system
  return html`<header class="topbar">
    <div class="title-block">
      <button type="button" class="icon-button sidebar-toggle" data-action="toggle-sidebar" aria-label="Collapse or expand navigation" aria-controls="sidebar">☰</button>
      <h1>AUttar Admin <span class="subtitle">Live evaluation dashboard</span></h1>
      <span class="env-badge env-${state.session.environment}">${titleCase(state.session.environment)}</span>
    </div>
    <div class="status-block">
      <span class="connection connection-${state.connection}" role="status"><span class="dot" aria-hidden="true"></span>${CONNECTION_TEXT[state.connection]}</span>
      <span class="meta-item" title="${system.provider} · ${system.retrieval} · snapshot ${system.snapshot_id}">Model <strong>${system.model}</strong></span>
      <span class="meta-item" id="updated-item">Updated <strong id="updated-ago">${relative(state.lastUpdated, state.now)}</strong></span>
      <button type="button" class="refresh-toggle ${state.paused ? 'paused' : state.connection === 'connected' ? 'live' : 'retrying'}" data-action="toggle-refresh" aria-pressed="${!state.paused}">
        <span class="pulse" aria-hidden="true"></span>${state.paused
          ? `Auto-refresh paused${state.pausedReason ? ` (${state.pausedReason})` : ''}`
          : state.connection === 'connected' ? `Auto-refresh every ${state.refreshSeconds} s` : 'Retrying with back-off'}
      </button>
      <span class="profile"><span class="avatar" aria-hidden="true">${state.session.username.slice(0, 1).toUpperCase()}</span>
        <span class="profile-name">${state.session.username}</span>
        <button type="button" class="link-button" data-action="logout">Sign out</button></span>
    </div>
  </header>`
}

export function sidebar(active: RouteId, collapsed: boolean): SafeHtml {
  return html`<nav id="sidebar" class="sidebar${collapsed ? ' collapsed' : ''}" aria-label="Admin sections">
    <div class="brand"><img src="${BRAND}favicon.svg" alt="" width="28" height="28"><span class="brand-text">AUttar</span></div>
    <ul>${ROUTES.map((route) => html`<li><a href="#/${route.id}" ${route.id === active ? html`aria-current="page"` : ''}
      title="${route.label}"><span class="nav-icon" aria-hidden="true">${route.icon}</span><span class="nav-label">${route.label}</span></a></li>`)}</ul>
    <p class="sidebar-note">Admin data stays on this server. Question text from live traffic is never stored.</p>
  </nav>`
}

export function banner(connection: Connection, error: string | null): SafeHtml {
  if (connection === 'disconnected') {
    return html`<div class="banner banner-error" role="alert"><strong>Disconnected.</strong> The backend has not answered. Values below are from the last successful update and are not live. <button type="button" class="link-button" data-action="retry">Retry now</button></div>`
  }
  if (connection === 'reconnecting') {
    return html`<div class="banner banner-warn" role="status">The last update failed. Retrying…</div>`
  }
  return error ? html`<div class="banner banner-warn" role="alert">${error}</div>` : html``
}

export function rangePicker(current: RangeKey, ranges: RangeKey[] = ['24h', '7d', '30d', 'all']): SafeHtml {
  const labels: Record<RangeKey, string> = { '24h': '24 hours', '7d': '7 days', '30d': '30 days', all: 'All time' }
  return html`<div class="range-picker" role="group" aria-label="Time range">${ranges.map((range) => html`<button type="button"
    data-action="set-range" data-range="${range}" aria-pressed="${range === current}">${labels[range]}</button>`)}</div>`
}

export function pageHeader(title: string, intro: string, controls: SafeHtml | string = ''): SafeHtml {
  return html`<div class="page-header"><div><h2>${title}</h2><p class="intro">${intro}</p></div><div class="controls">${controls}</div></div>`
}

export function loginView(error: string | null, busy: boolean): SafeHtml {
  return html`<main class="login-shell">
    <form class="login-card card" data-form="login" novalidate>
      <img src="${BRAND}autter-logo.svg" alt="AUttar" class="login-logo">
      <h1>Admin sign in</h1>
      <p class="intro">For authorised AUttar operators. Accounts are created on the server with the admin command line tool.</p>
      <label>Username<input name="username" autocomplete="username" required maxlength="64" autocapitalize="none" spellcheck="false"></label>
      <label>Password<input name="password" type="password" autocomplete="current-password" required maxlength="256"></label>
      ${error ? html`<p class="form-error" role="alert">${error}</p>` : ''}
      <button type="submit" class="primary" ${busy ? html`disabled` : ''}>${busy ? 'Signing in…' : 'Sign in'}</button>
    </form>
  </main>`
}

export function tile(label: string, value: string, note = '', tone = ''): SafeHtml {
  return html`<div class="tile card ${tone}"><p class="tile-label">${label}</p><p class="tile-value">${value}</p>${note ? html`<p class="tile-note">${note}</p>` : ''}</div>`
}
