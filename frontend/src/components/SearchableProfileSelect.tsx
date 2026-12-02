import { useEffect, useMemo, useRef, useState } from 'react'
import type { KeyboardEvent } from 'react'
import { Check, ChevronDown, Search, X } from 'lucide-react'
import type { ModelProfile } from '@/types'

// Native <select> cannot be filtered; with hundreds of gateway models the role
// picker was unusable without typing to narrow the list (2026-12-02).

export function profileOptionLabel(p: ModelProfile): string {
    return `[${p.provider_display_name || p.provider_type}] ${p.display_name} (${p.model_name})`
}

/** Case-insensitive; every whitespace-separated keyword must match (AND). */
export function filterProfiles(profiles: ModelProfile[], query: string): ModelProfile[] {
    const keywords = query.trim().toLowerCase().split(/\s+/).filter(Boolean)
    if (keywords.length === 0) return profiles
    return profiles.filter((p) => {
        const haystack = profileOptionLabel(p).toLowerCase()
        return keywords.every((kw) => haystack.includes(kw))
    })
}

interface SearchableProfileSelectProps {
    value: string
    onChange: (profileId: string) => void
    profiles: ModelProfile[]
    emptyLabel: string
    className?: string
}

export default function SearchableProfileSelect({
    value,
    onChange,
    profiles,
    emptyLabel,
    className = '',
}: SearchableProfileSelectProps) {
    const [open, setOpen] = useState(false)
    const [query, setQuery] = useState('')
    const rootRef = useRef<HTMLDivElement>(null)

    const filtered = useMemo(() => filterProfiles(profiles, query), [profiles, query])
    const selected = profiles.find((p) => p.id === value)
    const isFiltering = query.trim().length > 0

    useEffect(() => {
        if (!open) return
        const handlePointerDown = (e: MouseEvent) => {
            if (rootRef.current && !rootRef.current.contains(e.target as Node)) setOpen(false)
        }
        document.addEventListener('mousedown', handlePointerDown)
        return () => document.removeEventListener('mousedown', handlePointerDown)
    }, [open])

    const choose = (profileId: string) => {
        onChange(profileId)
        setOpen(false)
        setQuery('')
    }

    const handleKeyDown = (e: KeyboardEvent<HTMLInputElement>) => {
        if (e.key === 'Escape') {
            setOpen(false)
        } else if (e.key === 'Enter' && isFiltering && filtered.length > 0) {
            e.preventDefault()
            choose(filtered[0].id)
        }
    }

    const optionClass = (active: boolean) =>
        `w-full flex items-center gap-1.5 px-3 py-1.5 text-left text-xs transition-colors ${
            active
                ? 'bg-indigo-50 text-indigo-700 dark:bg-indigo-950/40 dark:text-indigo-300'
                : 'text-slate-700 hover:bg-slate-100 dark:text-slate-300 dark:hover:bg-slate-800'
        }`

    return (
        <div ref={rootRef} className={`relative ${className}`}>
            <button
                type="button"
                onClick={() => setOpen((v) => !v)}
                className="w-full flex items-center justify-between gap-2 text-xs rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 p-2 text-left text-slate-800 dark:text-slate-200"
            >
                <span className="truncate">{selected ? profileOptionLabel(selected) : emptyLabel}</span>
                <ChevronDown className="w-3.5 h-3.5 shrink-0 text-slate-400" />
            </button>

            {open && (
                <div className="absolute z-30 mt-1 w-full min-w-[18rem] rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 shadow-lg">
                    <div className="flex items-center gap-1.5 border-b border-slate-200 dark:border-slate-700 px-2 py-1.5">
                        <Search className="w-3.5 h-3.5 shrink-0 text-slate-400" />
                        <input
                            autoFocus
                            type="text"
                            value={query}
                            onChange={(e) => setQuery(e.target.value)}
                            onKeyDown={handleKeyDown}
                            placeholder="搜索模型，如 gemini flash"
                            className="w-full bg-transparent text-xs text-slate-800 dark:text-slate-200 focus:outline-none"
                        />
                        {isFiltering && (
                            <button
                                type="button"
                                aria-label="清除搜索"
                                onClick={() => setQuery('')}
                                className="text-slate-400 hover:text-slate-600 dark:hover:text-slate-200"
                            >
                                <X className="w-3.5 h-3.5" />
                            </button>
                        )}
                    </div>
                    <div className="px-3 pt-1.5 text-[10px] text-slate-400">
                        {isFiltering ? `显示 ${filtered.length} / ${profiles.length} 个` : `共 ${profiles.length} 个`}
                    </div>
                    <div className="max-h-72 overflow-y-auto py-1">
                        <button type="button" onClick={() => choose('')} className={optionClass(value === '')}>
                            {value === '' && <Check className="w-3 h-3 shrink-0" />}
                            <span>{emptyLabel}</span>
                        </button>
                        {filtered.map((p) => (
                            <button
                                key={p.id}
                                type="button"
                                onClick={() => choose(p.id)}
                                className={optionClass(p.id === value)}
                            >
                                {p.id === value && <Check className="w-3 h-3 shrink-0" />}
                                <span className="truncate">{profileOptionLabel(p)}</span>
                            </button>
                        ))}
                        {isFiltering && filtered.length === 0 && (
                            <div className="px-3 py-2 text-xs text-slate-400">没有匹配的模型</div>
                        )}
                    </div>
                </div>
            )}
        </div>
    )
}
