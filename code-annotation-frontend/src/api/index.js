import axios from "axios";

function toType(obj) {
  return {}.toString.call(obj).match(/\s([a-zA-Z]+)/)[1].toLowerCase();
}

function filterNull(o) {
  for (var key in o) {
    if (o[key] === null) {
      delete o[key];
    }
    if (toType(o[key]) === "string") {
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
      data = params;
    } else if (method === "POST" || method === "PUT") {
      const fd = new URLSearchParams();
      for (const key in params) {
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
      if (err) {
        window.alert("api error, HTTP CODE: " + (res && res.status));
      }
      if (failure) failure(res && res.data);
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
