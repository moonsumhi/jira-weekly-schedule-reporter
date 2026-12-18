import type { RouteRecordRaw } from 'vue-router'

const routes: RouteRecordRaw[] = [
  {
    path: '/',
    component: () => import('layouts/MainLayout.vue'),
    children: [
      {
        path: 'spaces',
        meta: { requiresAuth: true, requiresPermission: 'spaces' },
        children: [
          { path: '', redirect: '/spaces/people' },
          { path: 'people', component: () => import('pages/spaces/PeoplePage.vue') },
          { path: 'rooms', component: () => import('pages/spaces/RoomsPage.vue') },
          {
            path: 'rooms/:roomId/plan',
            name: 'space-room-plan',
            component: () => import('pages/spaces/PlansPage.vue'),
            meta: { activeMenuLink: '/spaces/rooms' },
          },
          {
            path: 'plans',
            redirect: (to) => typeof to.query.room === 'string' && to.query.room
              ? { name: 'space-room-plan', params: { roomId: to.query.room } }
              : '/spaces/rooms',
          },
          {
            path: 'seats',
            redirect: (to) => typeof to.query.room === 'string' && to.query.room
              ? {
                  name: 'space-room-plan',
                  params: { roomId: to.query.room },
                  query: { person: to.query.person, seat: to.query.seat },
                }
              : '/spaces/rooms',
          },
        ],
      },
      {
        path: '',
        name: 'auth',
        component: () => import('pages/auth/AuthPage.vue'),
        meta: { guestOnly: true }
      },
      {
        path: 'app',
        name: 'app-home',
        component: () => import('pages/IndexPage.vue'),
        meta: { requiresAuth: true }
      },
      {
        path: 'watch',
        meta: { requiresAuth: true },
        children: [
          {
            path: 'timetable',
            meta: { requiresPermission: 'watch' },
            component: () => import('pages/watch/WatchTimeTablePage.vue')
          }
        ]
      },
      {
        path: 'asset',
        meta: { requiresAuth: true },
        children: [
          {
            path: 'list',
            meta: { requiresPermission: 'asset' },
            component: () => import('pages/asset/ServerAssetPage.vue')
          }
        ]
      },
      {
        path: 'inspection',
        meta: { requiresAuth: true },
        children: [
          {
            path: 'tasks',
            meta: { requiresPermission: 'server_check' },
            component: () => import('pages/inspection/InspectionTasksPage.vue')
          },
          {
            path: 'monthly-reports/:id?',
            meta: { requiresPermission: 'server_check' },
            component: () => import('pages/inspection/MonthlyInspectionReportPage.vue')
          },
          {
            path: 'health-summary',
            meta: { requiresPermission: 'server_check' },
            redirect: (to) => ({ path: '/inspection/health-servers', query: { ...to.query, tab: 'data' } })
          },
          {
            path: 'health-servers',
            meta: { requiresPermission: 'server_check' },
            component: () => import('pages/inspection/HealthServerListPage.vue')
          },
          {
            path: 'health-compare',
            meta: { requiresPermission: 'server_check' },
            redirect: (to) => ({ path: '/inspection/health-servers', query: { ...to.query, tab: 'compare' } })
          }
        ]
      },
      {
        path: 'job',
        meta: { requiresAuth: true },
        children: [
          {
            path: 'forms',
            component: () => import('pages/job/FormTemplatePage.vue')
          },
          {
            path: 'forms/:id',
            component: () => import('pages/job/FormTemplatePage.vue')
          }
        ]
      },
      {
        path: 'account',
        meta: { requiresAuth: true },
        children: [
          {
            path: 'my-page',
            component: () => import('pages/account/MyPage.vue')
          },
          {
            path: 'settings',
            component: () => import('pages/account/AccountSettingsPage.vue')
          }
        ]
      },
      {
        path: 'board',
        meta: { requiresAuth: true },
        children: [
          {
            path: ':boardId',
            component: () => import('pages/board/BoardPage.vue')
          },
          {
            path: ':boardId/write',
            component: () => import('pages/board/BoardPostFormPage.vue')
          },
          {
            path: ':boardId/post/:postId',
            component: () => import('pages/board/BoardPostDetailPage.vue')
          },
          {
            path: ':boardId/post/:postId/history',
            component: () => import('pages/board/BoardPostHistoryPage.vue')
          },
          {
            path: ':boardId/edit/:postId',
            component: () => import('pages/board/BoardPostFormPage.vue')
          }
        ]
      },
      {
        path: 'drive',
        meta: { requiresAuth: true },
        component: () => import('pages/drive/DrivePage.vue'),
      },
      {
        path: 'calendar',
        meta: { requiresAuth: true },
        children: [
          {
            path: '',
            meta: { requiresPermission: 'calendar' },
            component: () => import('pages/calendar/TeamCalendarPage.vue')
          }
        ]
      },
      {
        path: 'pm',
        meta: { requiresAuth: true, requiresPermission: 'pm' },
        children: [
          {
            path: 'dashboard',
            component: () => import('pages/pm/PmDashboardPage.vue')
          },
          {
            path: 'projects',
            component: () => import('pages/pm/ProjectListPage.vue')
          },
          {
            path: 'projects/:projectId',
            component: () => import('pages/pm/ProjectDetailPage.vue')
          },
          {
            path: 'projects/:projectId/board',
            component: () => import('pages/pm/ProjectBoardPage.vue')
          },
          {
            path: 'projects/:projectId/backlog',
            component: () => import('pages/pm/ProjectBacklogPage.vue')
          },
          {
            path: 'projects/:projectId/sprints',
            component: () => import('pages/pm/ProjectSprintsPage.vue')
          },
          {
            path: 'organizations',
            component: () => import('pages/pm/OrgListPage.vue')
          },
          {
            path: 'organizations/:orgId',
            component: () => import('pages/pm/OrgDetailPage.vue')
          },
          {
            path: 'work-status',
            component: () => import('pages/pm/WorkStatusPage.vue')
          },
          {
            path: 'annual-work',
            component: () => import('pages/pm/AnnualWorkPage.vue')
          },
          {
            path: 'recurring-issues',
            component: () => import('pages/pm/RecurringIssuePage.vue')
          },
          {
            path: 'weekly-report',
            component: () => import('pages/pm/WeeklyReportPage.vue')
          },
          {
            path: 'weekly-report/:id',
            component: () => import('pages/pm/WeeklyReportDetailPage.vue')
          },
          {
            path: 'monthly-report',
            component: () => import('pages/pm/MonthlyReportPage.vue')
          },
          {
            path: 'monthly-report/:id',
            meta: { activeMenuLink: '/pm/monthly-report' },
            component: () => import('pages/pm/MonthlyReportPage.vue')
          },
          // ── SR (Service Request) ────────────────────────────
          {
            path: 'sr/new',
            meta: { requiresPermission: 'sr' },
            component: () => import('pages/sr/SrRequestPage.vue')
          },
          {
            path: 'sr/my',
            meta: { requiresPermission: 'sr' },
            component: () => import('pages/sr/SrMyListPage.vue')
          },
          {
            path: 'sr/manage',
            meta: { requiresPermission: 'sr' },
            component: () => import('pages/sr/SrManagePage.vue')
          },
          {
            path: 'sr/deployments/:roundId?',
            meta: { requiresPermission: 'sr', requiresSrOperator: true, activeMenuLink: '/pm/sr/deployments' },
            component: () => import('pages/sr/SrDeploymentsPage.vue')
          },
          {
            path: 'sr/guide',
            meta: { requiresPermission: 'sr' },
            component: () => import('pages/guide/SrGuidePage.vue')
          },
          {
            path: 'sr/:id/edit',
            meta: { requiresPermission: 'sr' },
            component: () => import('pages/sr/SrRequestPage.vue')
          },
          {
            path: 'sr/:id',
            meta: { requiresPermission: 'sr' },
            component: () => import('pages/sr/SrDetailPage.vue')
          },
          {
            path: 'schedule/guide',
            component: () => import('pages/guide/ScheduleGuidePage.vue')
          },
        ]
      },
{
        path: 'notifications',
        name: 'notifications',
        meta: { requiresAuth: true },
        component: () => import('pages/notifications/NotificationsPage.vue')
      },
      {
        path: 'admin',
        meta: { requiresAuth: true, requiresAdmin: true },
        children: [
          {
            path: 'approvals',
            component: () => import('pages/auth/AdminApprovalPage.vue')
          },
          {
            path: 'users',
            component: () => import('pages/auth/AdminUserListPage.vue')
          },
          {
            path: 'departed-users',
            component: () => import('pages/auth/AdminDepartedUsersPage.vue')
          },
          {
            path: 'menus',
            component: () => import('pages/admin/MenuManagePage.vue')
          },
          {
            path: 'notices',
            component: () => import('pages/admin/NoticeManagePage.vue')
          },
          {
            path: 'env',
            component: () => import('pages/admin/EnvManagePage.vue')
          },
          {
            path: 'audit-log',
            component: () => import('pages/admin/AuditLogPage.vue')
          },
          {
            path: 'settings',
            component: () => import('pages/admin/SessionSettingsPage.vue')
          },
          {
            path: 'theme',
            component: () => import('pages/admin/ThemeSettingsPage.vue')
          }
        ]
      }
    ]
  },

  {
    path: '/pm/weekly-report/:id/print',
    meta: { requiresAuth: true },
    component: () => import('pages/pm/WeeklyReportPrintPage.vue')
  },

  {
    path: '/:catchAll(.*)*',
    component: () => import('pages/ErrorNotFound.vue')
  }
]

export default routes
