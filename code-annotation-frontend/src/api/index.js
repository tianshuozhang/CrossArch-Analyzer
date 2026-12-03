import axios from "axios";

function toType(obj) {
  return {}.toString.call(obj).match(/\s([a-zA-Z]+)/)[1].toLowerCase();
}

function isPlainObject(o) {
  return (
    o !== null &&
    typeof o === "object" &&
    (Object.getPrototypeOf(o) === Object.prototype || Object.getPrototypeOf(o) === null)
  );
}

function filterNull(o) {
  // 只处理普通对象；URLSearchParams / FormData 实例直接跳过
  // （for...in 会遍历 URLSearchParams 的方法名 size/append 等，
  //  把请求体毁成 size=2&append=function... —— 曾导致登录全部 400）
  if (!isPlainObject(o)) {
    return o;
  }
  for (var key in o) {
    if (o[key] === null) {
      delete o[key];
    } else if (toType(o[key]) === "string") {
      o[key] = o[key].trim();
    } else if (toType(o[key]) === "object") {
      o[key] = filterNull(o[key]);
    } else if (toType(o[key]) === "array") {
      o[key] = filterNull(o[key]);
    }
  }
  return o;
}

// 统一的 token 管理（登录后存入，退出时清除）
export function setToken(token) {
  window.localStorage.setItem("token", token);
}
export function getToken() {
  return window.localStorage.getItem("token");
}
export function clearToken() {
  window.localStorage.removeItem("token");
  window.localStorage.removeItem("userId");
}

function apiAxios(method, url, headers, params, success, failure) {
  // 后端所有接口读 request.form / request.files（form-data 或 urlencoded）
  // FormData 原样传；普通对象转成 URLSearchParams
  let data = null;
  if (params) {
    params = filterNull(params);
    if (params instanceof FormData) {
      // FormData 原样传（axios 走 multipart）
      data = params;
    } else if (params instanceof URLSearchParams) {
      // URLSearchParams 原样传（axios 走 x-www-form-urlencoded）
      data = params;
    } else if (method === "POST" || method === "PUT") {
      // 普通对象 → 手动转 URLSearchParams（用 Object.keys，
      // 避免 for...in 遍历原型链方法的坑）
      const fd = new URLSearchParams();
      for (const key of Object.keys(params)) {
        if (params[key] !== undefined && params[key] !== null) {
          fd.append(key, params[key]);
        }
      }
      data = fd;
    }
  }

  const requestHeaders = {};
  const token = getToken();
  if (token) {
    requestHeaders["Authorization"] = "Bearer " + token;
  }

  axios({
    method: method,
    url: url,
    data: data,
    params: method === "GET" || method === "DELETE" ? params : null,
    headers: requestHeaders,
    withCredentials: false,
  })
    .then(function (res) {
      if (res.data) {
        if (success) { success(res.data); }
      } else {
        if (failure) failure(res.data);
      }
    })
    .catch(function (err) {
      let res = err.response;
      // 401 = token 缺失/过期，跳回登录页
      if (res && res.status === 401) {
        clearToken();
        window.location.href = "/login";
        return;
      }
      // 4xx/5xx：把后端返回的 {state, description} 传给 failure 回调，
      // 由调用方展示具体错误（不再弹笼统 alert）
      if (failure) {
        failure(res && res.data);
      } else if (err && !res) {
        // 网络层错误（后端不可达等）
        console.error("api error:", err);
      }
    });
}

export default {
  get: function (url, headers, params, success, failure) {
    return apiAxios("GET", url, headers, params, success, failure);
  },
  post: function (url, headers, params, success, failure) {
    return apiAxios("POST", url, headers, params, success, failure);
  },
  put: function (url, headers, params, success, failure) {
    return apiAxios("PUT", url, headers, params, success, failure);
  },
  delete: function (url, headers, params, success, failure) {
    return apiAxios("DELETE", url, headers, params, success, failure);
  },
};
