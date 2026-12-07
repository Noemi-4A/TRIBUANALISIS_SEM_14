document.addEventListener('DOMContentLoaded', () => {
  const root = document.getElementById('normativeGuide');
  if (!root) return;

  const articles = JSON.parse(document.getElementById('guideArticlesData').textContent);
  const categories = JSON.parse(document.getElementById('guideCategoriesData').textContent);
  const categoryById = new Map(categories.map(category => [category.id, category]));
  const articleById = new Map(articles.map(article => [article.id, article]));
  const list = document.getElementById('guideArticleList');
  const search = document.getElementById('guideSearch');
  const tabs = [...root.querySelectorAll('[data-guide-category]')];
  const count = document.getElementById('guideResultCount');
  const emptyState = document.getElementById('guideEmptyState');
  let activeCategory = categories[0].id;
  let selectedArticle = articles.find(article => article.category === activeCategory);

  const normalize = value => value.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();

  function makeElement(tag, className, text) {
    const element = document.createElement(tag);
    if (className) element.className = className;
    if (text !== undefined) element.textContent = text;
    return element;
  }

  function selectArticle(article, focusDetail) {
    selectedArticle = article;
    const category = categoryById.get(article.category);
    document.getElementById('guideDetailPanel').dataset.articleId = article.id;
    document.getElementById('guideArticleTitle').textContent = article.title;
    document.getElementById('guideArticleSubtitle').textContent = article.subtitle;
    document.getElementById('guideArticleInterpretation').textContent = article.interpretation;
    const hasSpecificPurpose = Boolean(article.purpose);
    document.getElementById('guideArticlePurpose').textContent = article.purpose || article.treatment;
    document.getElementById('guidePurposeHeading').textContent = hasSpecificPurpose ? 'Finalidad' : 'Tratamiento';
    document.getElementById('guidePointsHeading').textContent = article.points_heading || 'Requisitos clave';
    document.getElementById('guideArticleExample').textContent = article.example;
    document.getElementById('guideArticleTreatment').textContent = article.treatment;
    document.getElementById('guideTreatmentBox').hidden = !hasSpecificPurpose;
    const preferentialNote = document.getElementById('guidePreferentialNote');
    preferentialNote.hidden = !article.special_text;
    document.getElementById('guidePreferentialHeading').textContent = article.special_heading || '';
    document.getElementById('guidePreferentialText').textContent = article.special_text || '';
    const source = document.querySelector('.guide-detail-source div');
    source.querySelector('span').textContent = `${category.short} · FUENTE OFICIAL`;
    source.querySelector('b').textContent = category.label;
    const sourceLink = document.getElementById('guideSourceLink');
    sourceLink.href = article.url;
    sourceLink.firstChild.textContent = `${article.link_text} `;

    const points = document.getElementById('guideArticlePoints');
    points.replaceChildren(...article.key_points.map(point => {
      const item = makeElement('li', '', point);
      return item;
    }));

    const related = document.getElementById('guideRelatedLinks');
    related.replaceChildren(...article.related
      .map(id => articleById.get(id))
      .filter(Boolean)
      .map(relatedArticle => {
        const button = makeElement('button', 'guide-related-link', relatedArticle.label);
        button.type = 'button';
        button.addEventListener('click', () => {
          activateCategory(relatedArticle.category, false);
          search.value = '';
          renderList(relatedArticle.id);
          selectArticle(relatedArticle, false);
        });
        return button;
      }));

    list.querySelectorAll('[data-guide-article]').forEach(option => {
      const active = option.dataset.guideArticle === article.id;
      option.classList.toggle('active', active);
      option.setAttribute('aria-selected', String(active));
    });
    if (focusDetail) document.getElementById('guideArticleTitle').focus({ preventScroll: true });
  }

  function renderList(preferredId) {
    const category = categoryById.get(activeCategory);
    const query = normalize(search.value.trim());
    const filtered = articles.filter(article => {
      if (article.category !== activeCategory) return false;
      if (!query) return true;
      const content = normalize([
        article.label,
        article.title,
        article.subtitle,
        article.kind,
        article.interpretation,
        article.key_points.join(' '),
        article.tags,
      ].join(' '));
      return content.includes(query);
    });

    document.getElementById('guideListShort').textContent = category.short;
    count.textContent = `${filtered.length} ${filtered.length === 1 ? 'artículo' : 'artículos'}`;
    list.replaceChildren(...filtered.map(article => {
      const option = makeElement('button', 'guide-article-option');
      option.type = 'button';
      option.setAttribute('role', 'option');
      option.setAttribute('aria-selected', String(article.id === (preferredId || selectedArticle.id)));
      option.dataset.guideArticle = article.id;
      const icon = makeElement('span', 'guide-option-icon', '§');
      icon.setAttribute('aria-hidden', 'true');
      const copy = makeElement('span', 'guide-option-copy');
      copy.append(makeElement('b', '', article.label), makeElement('small', '', article.subtitle));
      const arrow = makeElement('span', 'guide-option-arrow', '›');
      arrow.setAttribute('aria-hidden', 'true');
      option.append(icon, copy, arrow);
      option.classList.toggle('active', article.id === (preferredId || selectedArticle.id));
      option.addEventListener('click', () => selectArticle(article, false));
      return option;
    }));
    emptyState.hidden = filtered.length !== 0;
    if (filtered.length && !filtered.some(article => article.id === (preferredId || selectedArticle.id))) {
      selectArticle(filtered[0], false);
    } else if (preferredId) {
      const preferred = articleById.get(preferredId);
      if (preferred) selectArticle(preferred, false);
    }
  }

  function activateCategory(categoryId, resetSearch) {
    if (!categoryById.has(categoryId)) return;
    activeCategory = categoryId;
    if (resetSearch) search.value = '';
    tabs.forEach(tab => {
      const active = tab.dataset.guideCategory === categoryId;
      tab.classList.toggle('active', active);
      tab.setAttribute('aria-selected', String(active));
      tab.tabIndex = active ? 0 : -1;
    });
    renderList();
  }

  tabs.forEach(tab => tab.addEventListener('click', () => activateCategory(tab.dataset.guideCategory, true)));
  search.addEventListener('input', () => renderList());
  search.addEventListener('keydown', event => {
    if (event.key === 'Escape') {
      search.value = '';
      renderList();
      search.blur();
    }
  });
  document.addEventListener('keydown', event => {
    if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k' && root.isConnected) {
      event.preventDefault();
      search.focus();
    }
  });

  document.querySelectorAll('[data-guide-article]').forEach(option => {
    option.addEventListener('click', () => {
      const article = articleById.get(option.dataset.guideArticle);
      if (article) selectArticle(article, false);
    });
  });
  if (selectedArticle) selectArticle(selectedArticle, false);
});
