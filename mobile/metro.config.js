const path = require("path");
const { getDefaultConfig } = require("expo/metro-config");

// The app shows the same words as the website, from the same files.
const config = getDefaultConfig(__dirname);
config.watchFolders = [...(config.watchFolders ?? []), path.resolve(__dirname, "../frontend/src/i18n")];
module.exports = config;
