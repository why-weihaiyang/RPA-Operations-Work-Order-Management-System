/** 跨页面共享的可变状态 */
export var state = {
  currentPage: 'list-original',
  editingId: null,
  editingType: null,
  customerEditId: null,
  customerOptions: null,
  customersCache: [],
  customersByName: {},
  listState: { page: 1, data: [] },
  listPageType: '',
  statsProjectData: {},
  statsProjectCustomer: '',
  queryState: {
    type: '', status: '', customer: '', dateFrom: '', dateTo: '',
    keyword: '', issueCategory: '', issueStatus: '', acceptStatus: ''
  }
};

/** 运行时桥接，避免模块循环依赖（由 app.js 注入） */
export var bridge = {
  loadPage: null,
  refreshData: null,
  getYear: null
};
