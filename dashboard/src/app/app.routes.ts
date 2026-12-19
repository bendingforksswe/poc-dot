import { Routes } from '@angular/router';
import { Main } from './layout/main/main';
import { Devices } from './components/devices/devices';
import { Homes } from './components/homes/homes';
import { HomeRooms } from './components/homes/home-rooms/home-rooms';

export const routes: Routes = [
  {
    path: '',
    component: Main,
    children: [
      { path: 'homes', component: Homes },
      { path: 'home/:id/rooms', component: HomeRooms },
      { path: 'devices', component: Devices },
    ],
  },
  { path: '**', redirectTo: '' },
];
