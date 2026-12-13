/** content 模块端点：关卡、搜索、全音素发音媒体、文章 */
import { apiRequest } from '../client'
import type {
  ArticleCategoriesResponse,
  ArticleDetail,
  ArticlesResponse,
  LevelDetail,
  LevelsResponse,
  PhonemeArticulationResponse,
  SearchResponse,
} from '../generated/types'

export const contentApi = {
  levels(audience?: 'exam' | 'workplace', options: { signal?: AbortSignal } = {}) {
    const query = audience ? `?audience=${encodeURIComponent(audience)}` : ''
    return apiRequest<LevelsResponse>(`/levels${query}`, { signal: options.signal })
  },
  level(id: string, options: { signal?: AbortSignal } = {}) {
    return apiRequest<LevelDetail>(`/levels/${encodeURIComponent(id)}`, { signal: options.signal })
  },
  search(q: string, options: { signal?: AbortSignal } = {}) {
    return apiRequest<SearchResponse>(`/search?q=${encodeURIComponent(q)}`, { signal: options.signal })
  },
  /** 全音素发音媒体库：全部声母/韵母键的声道剖面与构音动画条目（发音库详情侧栏用） */
  phonemeArticulation(options: { signal?: AbortSignal } = {}) {
    return apiRequest<PhonemeArticulationResponse>('/phoneme-articulation', { signal: options.signal })
  },
  articleCategories() {
    return apiRequest<ArticleCategoriesResponse>('/article-categories')
  },
  articles(category?: string) {
    const query = category ? `?category=${encodeURIComponent(category)}` : ''
    return apiRequest<ArticlesResponse>(`/articles${query}`)
  },
  article(slug: string, options: { signal?: AbortSignal } = {}) {
    return apiRequest<ArticleDetail>(`/articles/${encodeURIComponent(slug)}`, { signal: options.signal })
  },
}
