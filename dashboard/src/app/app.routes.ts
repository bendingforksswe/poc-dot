import { Routes } from '@angular/router';
import { Main } from './layout/main/main';
import { Devices } from './components/devices/devices';
import { Homes } from './components/homes/homes';
import { HomeRooms } from './components/homes/home-rooms/home-rooms';
import { Login } from './components/login/login';
import { Register } from './components/register/register';
import { authGuard } from './guards/auth.guard';

export const routes: Routes = [
  {
    path: 'login',
    component: Login,
  },
  {
    path: 'register',
    component: Register,
  },
  {
    path: '',
    component: Main,
    canActivate: [authGuard],
    children: [
      { path: 'homes', component: Homes },
      { path: 'home/:id/rooms', component: HomeRooms },
      { path: 'devices', component: Devices },
    ],
  },
  { path: '**', redirectTo: '' },
];
