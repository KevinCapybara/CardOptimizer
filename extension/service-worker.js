// Earlier versions let Chrome open the panel without dispatching action.onClicked.
// Handle the action ourselves so Chrome grants activeTab on the product tab.
function useToolbarAction() {
  chrome.sidePanel.setPanelBehavior({ openPanelOnActionClick: false }).catch(console.error);
}

chrome.runtime.onInstalled.addListener(useToolbarAction);
chrome.runtime.onStartup.addListener(useToolbarAction);

chrome.action.onClicked.addListener((tab) => {
  if (!tab || tab.id == null || !chrome.sidePanel || !chrome.sidePanel.open) return;
  chrome.sidePanel.open({ tabId: tab.id }).catch(() => {});
});
