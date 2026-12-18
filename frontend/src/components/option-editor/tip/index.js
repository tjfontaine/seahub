import React from 'react';
import { gettext, mediaUrl } from '@/utils/constants';

import './index.css';

const Tip = ({ isSearchEnabled, hasAvailableOptions, searchValue, tip }) => {
  if (!hasAvailableOptions || !isSearchEnabled) {
    return (
      <div className="option-editor-no-results-tip option-editor-empty-tip">
        <img src={`${mediaUrl}img/no-results-48.png`} alt="" className="option-editor-empty-tip-img option-editor-empty-tip-img-light" />
        <img src={`${mediaUrl}img/no-results-48-dark.png`} alt="" className="option-editor-empty-tip-img option-editor-empty-tip-img-dark" />
        {tip}
      </div>
    );
  }

  if (searchValue) {
    return (
      <div className="option-editor-no-results-tip option-editor-empty-tip">
        <img src={`${mediaUrl}img/no-results-48.png`} alt="" className="option-editor-empty-tip-img option-editor-empty-tip-img-light" />
        <img src={`${mediaUrl}img/no-results-48-dark.png`} alt="" className="option-editor-empty-tip-img option-editor-empty-tip-img-dark" />
        {gettext('No results')}
      </div>
    );
  }

  return (
    <div className="option-editor-start-searching-tip option-editor-empty-tip">
      <img src={`${mediaUrl}img/start-searching.png`} alt="" className="option-editor-empty-tip-img option-editor-empty-tip-img-light" />
      <img src={`${mediaUrl}img/start-searching-dark.png`} alt="" className="option-editor-empty-tip-img option-editor-empty-tip-img-dark" />
      {gettext('Enter characters to start searching')}
    </div>
  );
};

export default Tip;
