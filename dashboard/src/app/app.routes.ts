import { Routes } from '@angular/router';
import { Main } from './layout/main/main';
import { Devices } from './components/devices/devices';
import { Homes } from './components/homes/homes';

export const routes: Routes = [
  {
    path: '',
    component: Main,
    children: [
      { path: 'homes', component: Homes },
      { path: 'devices', component: Devices },
    ],
  },
  { path: '**', redirectTo: '' },
];
