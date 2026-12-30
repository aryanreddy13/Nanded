const path = require("path");
const { getDefaultConfig } = require("expo/metro-config");

// The app shows the same words and the same solar system view as the website, from the same files.
const config = getDefaultConfig(__dirname);
config.watchFolders = [...(config.watchFolders ?? []), path.resolve(__dirname, "../frontend/src/i18n"), path.resolve(__dirname, "../frontend/src/utils")];
module.exports = config;
