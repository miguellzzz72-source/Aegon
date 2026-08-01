import {themes as prismThemes} from 'prism-react-renderer';
import type {Config} from '@docusaurus/types';
import type * as Preset from '@docusaurus/preset-classic';

const githubDocsEditUrl =
  'https://github.com/miguellzzz72-source/Aegon/edit/main/docs/';

const config: Config = {
  title: 'Aegon Robots',
  tagline:
    'An open-source evaluation framework for benchmarking AI and robots in the physical world',
  favicon: 'img/favicon.svg',
  headTags: [
    {
      tagName: 'link',
      attributes: {
        rel: 'icon',
        type: 'image/png',
        href: '/img/favicon.png',
      },
    },
  ],
  url: 'https://docs.aegonrobots.org',
  baseUrl: '/',
  organizationName: 'Aegon',
  projectName: 'aegon-robots',
  trailingSlash: true,
  onBrokenLinks: 'throw',
  onBrokenAnchors: 'throw',
  markdown: {
    format: 'detect',
    hooks: {
      onBrokenMarkdownLinks: 'throw',
    },
  },
  i18n: {
    defaultLocale: 'en',
    locales: ['en'],
  },
  presets: [
    [
      'classic',
      {
        docs: {
          path: '../docs',
          routeBasePath: '/',
          sidebarPath: './sidebars.ts',
          editUrl: ({docPath}) =>
            docPath === 'api/index.md'
              ? undefined
              : `${githubDocsEditUrl}${docPath}`,
        },
        blog: false,
        theme: {
          customCss: './src/css/custom.css',
        },
      } satisfies Preset.Options,
    ],
  ],
  plugins: [
    [
      '@easyops-cn/docusaurus-search-local',
      {
        docsRouteBasePath: '/',
        docsDir: '../docs',
        hashed: true,
        indexDocs: true,
        indexBlog: false,
        indexPages: true,
        language: ['en'],
        highlightSearchTermsOnTargetPage: true,
      },
    ],
  ],
  themeConfig: {
    image: 'img/social-card.png',
    colorMode: {
      respectPrefersColorScheme: true,
    },
    navbar: {
      title: 'Aegon Robots',
      logo: {
        alt: 'Aegon Robots logo',
        src: 'img/aegon-robots-logo.svg',
      },
      items: [
        {
          type: 'docSidebar',
          sidebarId: 'docsSidebar',
          position: 'left',
          label: 'Docs',
        },
        {
          href: 'https://github.com/miguellzzz72-source/Aegon',
          label: 'GitHub',
          position: 'right',
        },
      ],
    },
    footer: {
      style: 'light',
      links: [
        {
          title: 'Docs',
          items: [
            {label: 'Quickstart', to: '/guide/quickstart/'},
            {label: 'Concepts', to: '/guide/concepts/'},
            {label: 'API reference', to: '/api/'},
          ],
        },
        {
          title: 'Community',
          items: [
            {
              label: 'GitHub',
              href: 'https://github.com/miguellzzz72-source/Aegon',
            },
            {
              label: 'Issues',
              href: 'https://github.com/miguellzzz72-source/Aegon/issues',
            },
          ],
        },
        {
          title: 'More',
          items: [
            {label: 'Aegon', href: 'https://Aegon.org/'},
            {label: 'For LLMs: llms.txt', href: 'pathname:///llms.txt'},
          ],
        },
      ],
      copyright: `Copyright © ${new Date().getFullYear()} Aegon. Released under the <a href="https://github.com/miguellzzz72-source/Aegon/blob/main/LICENSE">MIT License</a>.`,
    },
    prism: {
      theme: prismThemes.github,
      darkTheme: prismThemes.dracula,
    },
  } satisfies Preset.ThemeConfig,
};

export default config;
