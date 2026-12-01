import i18n from 'i18next';
import { initReactI18next } from 'react-i18next';
import en from './locales/en';

// English only in Phase 1. The action-card languages (Telugu, Urdu with RTL, Hindi) come with Phase 3.
void i18n.use(initReactI18next).init({
  resources: { en: { translation: en } },
  lng: 'en',
  fallbackLng: 'en',
  interpolation: { escapeValue: false }, // React already escapes
});

export default i18n;
