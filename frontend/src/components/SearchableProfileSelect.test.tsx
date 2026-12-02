import { renderToStaticMarkup } from 'react-dom/server'
import { describe, expect, it } from 'vitest'

import SearchableProfileSelect, { filterProfiles, profileOptionLabel } from '@/components/SearchableProfileSelect'
import type { ModelProfile } from '@/types'

function profile(id: string, model: string, display = model): ModelProfile {
    return {
        id,
        user_id: 'u',
        provider_id: 'p',
        provider_display_name: '默认厂商 (openai)',
        provider_type: 'openai',
        model_name: model,
        display_name: display,
        is_default: false,
    }
}

const PROFILES = [
    profile('a', 'gemini-3.5-flash-low'),
    profile('b', 'gemini-4-hydrogen-xhigh'),
    profile('c', 'claude-opus-4-8'),
    profile('d', 'ai-studio/gemini-4-hydrogen', '推理模型 (ai-studio/gemini-4-hydrogen)'),
]

const ids = (list: ModelProfile[]) => list.map((p) => p.id)

describe('filterProfiles', () => {
    it('returns every profile for an empty or whitespace query', () => {
        expect(ids(filterProfiles(PROFILES, ''))).toEqual(['a', 'b', 'c', 'd'])
        expect(ids(filterProfiles(PROFILES, '   '))).toEqual(['a', 'b', 'c', 'd'])
    })

    it('matches case-insensitively and requires every keyword', () => {
        expect(ids(filterProfiles(PROFILES, 'GEMINI'))).toEqual(['a', 'b', 'd'])
        expect(ids(filterProfiles(PROFILES, ' hydrogen  gemini xhigh '))).toEqual(['b'])
    })

    it('also matches the display name and provider label', () => {
        expect(ids(filterProfiles(PROFILES, '推理模型'))).toEqual(['d'])
        expect(ids(filterProfiles(PROFILES, '默认厂商 opus'))).toEqual(['c'])
    })

    it('returns nothing when no profile matches', () => {
        expect(filterProfiles(PROFILES, 'no-such-model')).toEqual([])
    })
})

describe('SearchableProfileSelect', () => {
    it('shows the selected profile label when closed', () => {
        const html = renderToStaticMarkup(
            <SearchableProfileSelect value="c" onChange={() => {}} profiles={PROFILES} emptyLabel="(继承)" />,
        )
        expect(html).toContain(profileOptionLabel(PROFILES[2]))
        expect(html).not.toContain('搜索模型')
    })

    it('shows the empty label when nothing is bound', () => {
        const html = renderToStaticMarkup(
            <SearchableProfileSelect value="" onChange={() => {}} profiles={PROFILES} emptyLabel="(继承 Tier 默认 / 全局降级)" />,
        )
        expect(html).toContain('(继承 Tier 默认 / 全局降级)')
    })
})
