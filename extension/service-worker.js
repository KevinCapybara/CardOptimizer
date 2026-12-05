function enablePanelOnActionClick() {
  if (!chrome.sidePanel || !chrome.sidePanel.setPanelBehavior) return;
  chrome.sidePanel.setPanelBehavior({ openPanelOnActionClick: true }).catch(() => {});
}

chrome.runtime.onInstalled.addListener(enablePanelOnActionClick);
chrome.runtime.onStartup.addListener(enablePanelOnActionClick);

chrome.action.onClicked.addListener((tab) => {
  if (!tab || tab.id == null || !chrome.sidePanel || !chrome.sidePanel.open) return;
  chrome.sidePanel.open({ tabId: tab.id }).catch(() => {});
});
