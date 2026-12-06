import type { CustomDatabase } from '@/types/domain';

export interface DatabaseTemplateDefinition {
  key: string;
  name: string;
  description: string;
  icon: string;
  build: () => Omit<CustomDatabase, 'id' | 'createdAt' | 'updatedAt'>;
}

/**
 * Optional empty schema blueprints. Never pre-populates sample user records.
 */
export const DATABASE_TEMPLATES: DatabaseTemplateDefinition[] = [
  {
    key: 'coding-problems',
    name: 'Coding Problem Tracker',
    description: 'Schema for algorithmic problems, patterns, difficulty, and retry confidence.',
    icon: 'Code2',
    build: () => ({
      name: 'Coding Problem Tracker',
      description: 'Structured DSA practice log.',
      icon: 'Code2',
      favorite: false,
      properties: [
        { id: 'p-title', name: 'Problem', type: 'text' },
        { id: 'p-pattern', name: 'Pattern', type: 'select', options: ['DP', 'Graph', 'Two Pointers', 'Binary Search', 'Trees', 'Greedy'] },
        { id: 'p-diff', name: 'Difficulty', type: 'select', options: ['Easy', 'Medium', 'Hard'] },
        { id: 'p-status', name: 'Status', type: 'status', options: ['Todo', 'Solved w/ Hint', 'Solved Clean', 'Revisit'] },
        { id: 'p-time', name: 'Minutes', type: 'number' },
        { id: 'p-url', name: 'Link', type: 'url' },
        { id: 'p-clean', name: 'Optimal', type: 'checkbox' },
      ],
      records: [],
      views: [
        { id: 'v-table', name: 'All Problems', type: 'table' },
        { id: 'v-board', name: 'By Status', type: 'board', groupByPropertyId: 'p-status' },
      ],
    }),
  },
  {
    key: 'research-papers',
    name: 'Research Paper Matrix',
    description: 'Schema to compare papers across area, status, year, and takeaways.',
    icon: 'FileText',
    build: () => ({
      name: 'Research Paper Matrix',
      description: 'Structured literature synthesis matrix.',
      icon: 'FileText',
      favorite: false,
      properties: [
        { id: 'r-title', name: 'Paper Title', type: 'text' },
        { id: 'r-area', name: 'Area', type: 'multi_select', options: ['Theory', 'Systems', 'Empirical', 'Evaluation'] },
        { id: 'r-status', name: 'Reading Status', type: 'status', options: ['Queued', 'Skimmed', 'Deep Read', 'Implemented'] },
        { id: 'r-year', name: 'Year', type: 'number' },
        { id: 'r-url', name: 'Paper Link', type: 'url' },
        { id: 'r-takeaway', name: 'Core Insight', type: 'long_text' },
      ],
      records: [],
      views: [
        { id: 'v-table', name: 'Matrix', type: 'table' },
        { id: 'v-gallery', name: 'Cards', type: 'gallery' },
      ],
    }),
  },
  {
    key: 'books',
    name: 'Book Tracking',
    description: 'Schema for books, author, reading status, pages, and takeaways.',
    icon: 'BookOpen',
    build: () => ({
      name: 'Book Tracking',
      description: 'Personal reading list.',
      icon: 'BookOpen',
      favorite: false,
      properties: [
        { id: 'b-title', name: 'Title', type: 'text' },
        { id: 'b-author', name: 'Author', type: 'text' },
        { id: 'b-status', name: 'Status', type: 'status', options: ['To Read', 'Reading', 'Completed', 'Reference'] },
        { id: 'b-pages', name: 'Pages', type: 'number' },
        { id: 'b-notes', name: 'Takeaways', type: 'long_text' },
      ],
      records: [],
      views: [
        { id: 'v-table', name: 'Library Table', type: 'table' },
        { id: 'v-gallery', name: 'Shelf', type: 'gallery' },
      ],
    }),
  },
  {
    key: 'internships',
    name: 'Application Tracker',
    description: 'Schema for target roles, deadlines, referral status, and interview stages.',
    icon: 'Briefcase',
    build: () => ({
      name: 'Application Tracker',
      description: 'Pipeline for applications and interviews.',
      icon: 'Briefcase',
      favorite: false,
      properties: [
        { id: 'i-company', name: 'Organization', type: 'text' },
        { id: 'i-role', name: 'Role', type: 'text' },
        { id: 'i-stage', name: 'Stage', type: 'status', options: ['Target', 'Applied', 'Screen', 'Interview', 'Offer', 'Closed'] },
        { id: 'i-deadline', name: 'Deadline', type: 'date' },
        { id: 'i-url', name: 'Posting URL', type: 'url' },
        { id: 'i-ref', name: 'Referral', type: 'checkbox' },
      ],
      records: [],
      views: [
        { id: 'v-board', name: 'Pipeline Board', type: 'board', groupByPropertyId: 'i-stage' },
        { id: 'v-table', name: 'Applications Table', type: 'table' },
      ],
    }),
  },
  {
    key: 'project-ideas',
    name: 'Project Ideas',
    description: 'Schema to evaluate ideas by domain, validation stage, and impact.',
    icon: 'Lightbulb',
    build: () => ({
      name: 'Project Ideas',
      description: 'Backlog of project ideas.',
      icon: 'Lightbulb',
      favorite: false,
      properties: [
        { id: 'pi-name', name: 'Idea', type: 'text' },
        { id: 'pi-domain', name: 'Domain', type: 'text' },
        { id: 'pi-status', name: 'Validation', type: 'status', options: ['Spark', 'Scoped', 'Prototyping', 'Graduated'] },
        { id: 'pi-impact', name: 'Impact (1-5)', type: 'number' },
        { id: 'pi-notes', name: 'Architecture Note', type: 'long_text' },
      ],
      records: [],
      views: [
        { id: 'v-table', name: 'Ideas', type: 'table' },
        { id: 'v-gallery', name: 'Cards', type: 'gallery' },
      ],
    }),
  },
];
