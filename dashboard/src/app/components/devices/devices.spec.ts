import { provideHttpClient } from '@angular/common/http';
import { provideHttpClientTesting, HttpTestingController } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { Devices } from './devices';

describe('Devices', () => {
  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [Devices],
      providers: [provideHttpClient(), provideHttpClientTesting()],
    }).compileComponents();
  });

  it('requests all devices', () => {
    const fixture = TestBed.createComponent(Devices);
    fixture.detectChanges();

    const request = TestBed.inject(HttpTestingController).expectOne('/db/devices');
    expect(request.request.method).toBe('GET');
    request.flush([]);
  });
});
